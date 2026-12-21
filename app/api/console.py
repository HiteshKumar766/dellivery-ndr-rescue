import json
import logging
import uuid
from collections import Counter
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agent.orchestrator import (
    build_opening_message,
    handle_customer_message,
    send_single_reminder,
)
from app.api.eval import upsert_shipment_from_tms
from app.config import settings
from app.db.connection import get_db
from app.db.models import Conversation, Message, Shipment, TimelineEvent, WritebackLog, utcnow
from app.safety.pii import mask_pii
from app.tms.client import TMSClient
from app.tms.writeback import add_timeline_event

logger = logging.getLogger("console_api")
router = APIRouter(tags=["console"])


def _mask_phone(phone: Optional[str]) -> str:
    if not phone:
        return "N/A"
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    if len(digits) < 4:
        return "****"
    return "*" * (len(digits) - 4) + digits[-4:]


def _mask_name(name: Optional[str]) -> str:
    if not name:
        return "Customer"
    parts = str(name).strip().split()
    return " ".join(p[0] + "*" * max(len(p) - 1, 2) for p in parts[:2])


def _serialize_message(m: Message) -> Dict[str, Any]:
    return {
        "id": m.id,
        "role": m.role,
        "text": m.text,
        "masked_text": m.masked_text or m.text,
        "language": m.language,
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "metadata": json.loads(m.metadata_json) if m.metadata_json else None,
    }


def _serialize_shipment_summary(s: Shipment, conv: Optional[Conversation]) -> Dict[str, Any]:
    return {
        "awb": s.awb,
        "ndr_id": s.ndr_id,
        "brand": s.brand,
        "reason_code": s.reason_code,
        "courier_remark": s.courier_remark,
        "attempt_no": s.attempt_no,
        "payment_mode": s.payment_mode,
        "cod_amount": s.cod_amount,
        "customer_name": _mask_name(s.customer_name),
        "customer_phone": _mask_phone(s.customer_phone),
        "preferred_language": s.preferred_language,
        "address_city": s.address_city,
        "address_pincode": s.address_pincode,
        "status": s.status,
        "outcome": s.outcome,
        "opted_out": bool(s.opted_out),
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        "conversation": {
            "id": conv.id,
            "source": conv.source,
            "language": conv.language,
            "state": conv.state,
            "final_action": conv.final_action,
            "human_takeover": bool(conv.human_takeover),
            "reminder_sent": bool(conv.reminder_sent),
            "turn_count": conv.turn_count or 0,
            "estimated_cost_inr": round(float(conv.estimated_cost_inr or 0.0), 4),
        } if conv else None,
    }


class ChatStartRequest(BaseModel):
    awb: str


class TextRequest(BaseModel):
    text: str


class TakeoverRequest(BaseModel):
    enabled: bool


@router.get("/api/ops/metrics")
def get_ops_metrics(db: Session = Depends(get_db)):
    shipments = db.query(Shipment).all()
    convs = db.query(Conversation).all()
    writebacks = db.query(WritebackLog).all()

    status_counts = Counter(s.status for s in shipments)
    reason_counts = Counter(s.reason_code for s in shipments)
    outcome_counts = Counter(s.outcome for s in shipments if s.outcome)
    lang_counts = Counter(c.language for c in convs if c.language)
    brand_counts = Counter(s.brand for s in shipments if s.brand)

    total_shipments = len(shipments)
    rescued = sum(1 for s in shipments if s.outcome in ("reattempt", "address_update", "prepaid"))
    contacted_or_done = sum(1 for s in shipments if s.status != "open")
    rescue_rate_pct = round((rescued / contacted_or_done) * 100, 1) if contacted_or_done else 0.0

    total_cost_inr = sum(float(c.estimated_cost_inr or 0.0) for c in convs)
    total_in_tokens = sum(int(c.llm_input_tokens or 0) for c in convs)
    total_out_tokens = sum(int(c.llm_output_tokens or 0) for c in convs)
    avg_cost_per_conv = round(total_cost_inr / len(convs), 4) if convs else 0.0
    cost_per_rescue = round(total_cost_inr / rescued, 4) if rescued else 0.0

    return {
        "total_shipments": total_shipments,
        "total_conversations": len(convs),
        "rescued_count": rescued,
        "rescue_rate_pct": rescue_rate_pct,
        "opted_out_count": status_counts.get("opted_out", 0),
        "escalated_count": status_counts.get("escalated", 0),
        "rto_count": status_counts.get("rto_confirmed", 0),
        "human_takeover_count": sum(1 for c in convs if c.human_takeover),
        "reminders_sent": sum(1 for c in convs if c.reminder_sent),
        "total_writebacks": len(writebacks),
        "writebacks_succeeded": sum(1 for w in writebacks if w.status in ("succeeded", "reconciled")),
        "total_cost_inr": round(total_cost_inr, 4),
        "avg_cost_per_conv_inr": avg_cost_per_conv,
        "cost_per_rescue_inr": cost_per_rescue,
        "total_input_tokens": total_in_tokens,
        "total_output_tokens": total_out_tokens,
        "status_counts": dict(status_counts),
        "reason_counts": dict(reason_counts),
        "outcome_counts": dict(outcome_counts),
        "language_counts": dict(lang_counts),
        "brands": sorted(brand_counts.keys()),
    }


@router.get("/api/ops/shipments")
def list_ops_shipments(
    status: Optional[str] = Query(None),
    reason_code: Optional[str] = Query(None),
    brand: Optional[str] = Query(None),
    language: Optional[str] = Query(None),
    outcome: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(Shipment)
    if status:
        query = query.filter(Shipment.status == status)
    if reason_code:
        query = query.filter(Shipment.reason_code == reason_code)
    if brand:
        query = query.filter(Shipment.brand == brand)
    if outcome:
        query = query.filter(Shipment.outcome == outcome)
    if q:
        like_q = f"%{q.strip()}%"
        query = query.filter(
            (Shipment.awb.ilike(like_q))
            | (Shipment.brand.ilike(like_q))
            | (Shipment.address_city.ilike(like_q))
            | (Shipment.address_pincode.ilike(like_q))
        )

    fetch_cap = 500 if language else limit
    shipments = query.order_by(Shipment.updated_at.desc()).limit(fetch_cap).all()

    results = []
    for s in shipments:
        latest_conv = (
            db.query(Conversation)
            .filter(Conversation.awb == s.awb)
            .order_by(Conversation.updated_at.desc())
            .first()
        )
        if language:
            conv_lang = latest_conv.language if latest_conv else s.preferred_language
            if conv_lang != language:
                continue
        results.append(_serialize_shipment_summary(s, latest_conv))
        if len(results) >= limit:
            break

    return {"items": results, "count": len(results)}


@router.get("/api/ops/shipments/{awb}")
async def get_ops_shipment_detail(
    awb: str,
    verify_tms: bool = Query(False),
    db: Session = Depends(get_db),
):
    s = db.query(Shipment).filter(Shipment.awb == awb).first()
    if not s:
        raise HTTPException(status_code=404, detail="Shipment not found")

    convs = (
        db.query(Conversation)
        .filter(Conversation.awb == awb)
        .order_by(Conversation.updated_at.desc())
        .all()
    )
    latest_conv = convs[0] if convs else None
    messages = []
    if latest_conv:
        msgs = (
            db.query(Message)
            .filter(Message.conversation_id == latest_conv.id)
            .order_by(Message.id.asc())
            .all()
        )
        messages = [_serialize_message(m) for m in msgs]

    events = (
        db.query(TimelineEvent)
        .filter(TimelineEvent.awb == awb)
        .order_by(TimelineEvent.id.asc())
        .all()
    )
    writebacks = (
        db.query(WritebackLog)
        .filter(WritebackLog.awb == awb)
        .order_by(WritebackLog.id.desc())
        .all()
    )

    live_tms = None
    if verify_tms and settings.tms_api_key:
        try:
            key = (latest_conv.tms_api_key if latest_conv and latest_conv.tms_api_key else settings.tms_api_key)
            live_tms = await TMSClient(api_key=key).get_shipment(awb)
        except Exception as exc:
            live_tms = {"error": type(exc).__name__}

    return {
        "shipment": {
            **_serialize_shipment_summary(s, latest_conv),
            "address_line1": s.address_line1,
            "address_landmark": s.address_landmark,
            "attempted_at": s.attempted_at,
            "resolved_at": s.resolved_at.isoformat() if s.resolved_at else None,
        },
        "conversation": {
            "id": latest_conv.id,
            "source": latest_conv.source,
            "language": latest_conv.language,
            "state": latest_conv.state,
            "final_action": latest_conv.final_action,
            "human_takeover": bool(latest_conv.human_takeover),
            "reminder_sent": bool(latest_conv.reminder_sent),
            "abuse_strikes": latest_conv.abuse_strikes or 0,
            "turn_count": latest_conv.turn_count or 0,
            "llm_input_tokens": latest_conv.llm_input_tokens or 0,
            "llm_output_tokens": latest_conv.llm_output_tokens or 0,
            "estimated_cost_inr": round(float(latest_conv.estimated_cost_inr or 0.0), 4),
            "pending_action": json.loads(latest_conv.pending_action_json) if latest_conv.pending_action_json else None,
        } if latest_conv else None,
        "messages": messages,
        "timeline": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "summary": e.summary,
                "payload": json.loads(e.payload_json) if e.payload_json else None,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in events
        ],
        "writebacks": [
            {
                "id": w.id,
                "action": w.action,
                "status": w.status,
                "idempotency_key": w.idempotency_key,
                "payload": json.loads(w.payload_json) if w.payload_json else None,
                "created_at": w.created_at.isoformat() if w.created_at else None,
            }
            for w in writebacks
        ],
        "live_tms": live_tms,
    }


@router.post("/api/ops/sync")
async def sync_ndrs_from_tms(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    if not settings.tms_api_key:
        raise HTTPException(status_code=400, detail="TMS_API_KEY is not configured")

    client = TMSClient(api_key=settings.tms_api_key)
    per_page = min(limit, 100)
    max_pages = max(1, (limit + per_page - 1) // per_page)
    try:
        ndrs = await client.list_all_ndrs(per_page=per_page, max_pages=max_pages)
    except Exception as exc:
        logger.error("TMS sync failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Could not sync NDRs from TMS sandbox")

    synced = 0
    created = 0
    for ndr in ndrs[:limit]:
        awb = ndr.get("awb")
        if not awb:
            continue
        existing = db.query(Shipment).filter(Shipment.awb == awb).first()
        is_new = existing is None
        s = upsert_shipment_from_tms(db, ndr, awb)
        if is_new:
            s.status = "open"
            add_timeline_event(db, awb, "ndr_synced", f"Synced from TMS ({s.reason_code}, attempt {s.attempt_no})")
            db.commit()
            created += 1
        synced += 1

    return {"synced": synced, "newly_added": created}


@router.post("/api/ops/conversations/{conv_id}/takeover")
def toggle_human_takeover(
    conv_id: str,
    req: TakeoverRequest,
    db: Session = Depends(get_db),
):
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    conv.human_takeover = req.enabled
    conv.updated_at = utcnow()
    add_timeline_event(
        db,
        conv.awb,
        "human_takeover_enabled" if req.enabled else "human_takeover_released",
        "Ops desk took over conversation (AI paused)." if req.enabled else "Ops desk handed conversation back to AI.",
    )
    db.commit()
    return {"conversation_id": conv.id, "human_takeover": conv.human_takeover}


@router.post("/api/ops/conversations/{conv_id}/ops-reply")
def send_ops_reply(
    conv_id: str,
    req: TextRequest,
    db: Session = Depends(get_db),
):
    text = req.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Reply text cannot be empty")
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    shipment = db.query(Shipment).filter(Shipment.awb == conv.awb).first()
    if not shipment:
        raise HTTPException(status_code=404, detail="Shipment not found")
    if shipment.opted_out:
        raise HTTPException(status_code=409, detail="Customer opted out (STOP); cannot send messages")

    if not conv.human_takeover:
        conv.human_takeover = True
        add_timeline_event(db, conv.awb, "human_takeover_enabled", "Auto-enabled human takeover on ops reply.")

    masked = mask_pii(
        text,
        customer_name=shipment.customer_name,
        customer_phone=shipment.customer_phone,
        known_address=shipment.address_line1,
    )
    msg = Message(
        conversation_id=conv.id,
        role="ops",
        text=text,
        masked_text=masked,
        language=conv.language,
    )
    db.add(msg)
    conv.updated_at = utcnow()
    add_timeline_event(db, conv.awb, "ops_message_sent", "Ops agent replied to customer.", {"preview": masked[:80]})
    db.commit()
    db.refresh(msg)
    return {"message": _serialize_message(msg), "human_takeover": True}


@router.post("/api/ops/conversations/{conv_id}/reminder")
def trigger_reminder(conv_id: str, db: Session = Depends(get_db)):
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    shipment = db.query(Shipment).filter(Shipment.awb == conv.awb).first()
    if not shipment:
        raise HTTPException(status_code=404, detail="Shipment not found")

    result = send_single_reminder(db, conv, shipment)
    return {**result, "status": shipment.status, "state": conv.state, "reminder_sent": bool(conv.reminder_sent)}


@router.post("/api/chat/start")
async def start_web_chat(req: ChatStartRequest, db: Session = Depends(get_db)):
    awb = req.awb.strip()
    if not awb:
        raise HTTPException(status_code=400, detail="AWB is required")

    shipment = db.query(Shipment).filter(Shipment.awb == awb).first()
    if not shipment or shipment.status == "open":
        client = TMSClient(api_key=settings.tms_api_key)
        try:
            ndr = await client.get_ndr_by_awb(awb)
            if not ndr:
                ndr = await client.get_shipment(awb)
        except Exception as exc:
            logger.error("TMS lookup failed for web chat awb=%s: %s", awb, type(exc).__name__)
            raise HTTPException(status_code=502, detail="Could not reach TMS sandbox")
        if not ndr:
            raise HTTPException(status_code=404, detail="AWB not found in TMS sandbox")
        shipment = upsert_shipment_from_tms(db, ndr, awb)

    conv_id = f"web-{uuid.uuid4().hex[:10]}"
    opening_text, lang = build_opening_message(shipment)
    conv = Conversation(
        id=conv_id,
        awb=shipment.awb,
        source="web",
        tms_api_key=settings.tms_api_key,
        language=lang,
        state="closed" if shipment.opted_out else "awaiting_response",
    )
    db.add(conv)
    if shipment.status == "open":
        shipment.status = "contacted"
    add_timeline_event(db, shipment.awb, "conversation_started", f"Started web chat {conv_id} ({lang})")

    if not shipment.opted_out:
        db.add(Message(conversation_id=conv_id, role="agent", text=opening_text, masked_text=opening_text, language=lang))
        add_timeline_event(db, shipment.awb, "customer_contacted", f"Sent opening message ({lang})")
    db.commit()

    msgs = db.query(Message).filter(Message.conversation_id == conv_id).order_by(Message.id.asc()).all()
    return {
        "conversation_id": conv_id,
        "awb": shipment.awb,
        "shipment": _serialize_shipment_summary(shipment, conv),
        "messages": [_serialize_message(m) for m in msgs],
    }


@router.get("/api/chat/{conv_id}")
def get_web_chat(conv_id: str, db: Session = Depends(get_db)):
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    shipment = db.query(Shipment).filter(Shipment.awb == conv.awb).first()
    msgs = db.query(Message).filter(Message.conversation_id == conv_id).order_by(Message.id.asc()).all()
    return {
        "conversation_id": conv.id,
        "awb": conv.awb,
        "state": conv.state,
        "final_action": conv.final_action,
        "language": conv.language,
        "human_takeover": bool(conv.human_takeover),
        "reminder_sent": bool(conv.reminder_sent),
        "opted_out": bool(shipment.opted_out) if shipment else False,
        "cost_inr": round(float(conv.estimated_cost_inr or 0.0), 4),
        "messages": [_serialize_message(m) for m in msgs],
    }


@router.post("/api/chat/{conv_id}/messages")
async def send_web_chat_message(conv_id: str, req: TextRequest, db: Session = Depends(get_db)):
    text = req.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Message cannot be empty")
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    shipment = db.query(Shipment).filter(Shipment.awb == conv.awb).first()
    if not shipment:
        raise HTTPException(status_code=404, detail="Shipment not found")

    await handle_customer_message(db, conv, shipment, text)
    db.refresh(conv)
    db.refresh(shipment)
    msgs = db.query(Message).filter(Message.conversation_id == conv_id).order_by(Message.id.asc()).all()
    return {
        "conversation_id": conv.id,
        "awb": conv.awb,
        "state": conv.state,
        "final_action": conv.final_action,
        "language": conv.language,
        "human_takeover": bool(conv.human_takeover),
        "reminder_sent": bool(conv.reminder_sent),
        "opted_out": bool(shipment.opted_out),
        "cost_inr": round(float(conv.estimated_cost_inr or 0.0), 4),
        "messages": [_serialize_message(m) for m in msgs],
    }
