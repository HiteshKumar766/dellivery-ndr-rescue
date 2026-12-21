import logging
import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agent.orchestrator import build_opening_message, handle_customer_message
from app.config import settings
from app.db.connection import get_db
from app.db.models import Conversation, Message, Shipment
from app.tms.client import TMSClient
from app.tms.writeback import add_timeline_event

logger = logging.getLogger("eval_api")
router = APIRouter(prefix="/api/eval", tags=["eval"])


def _require_eval_enabled() -> None:
    if not settings.enable_eval_hooks:
        raise HTTPException(status_code=404, detail="Eval hooks are disabled")


class StartEvalRequest(BaseModel):
    awb: str
    tms_api_key: str


class EvalMessageRequest(BaseModel):
    text: str


class ReplyItem(BaseModel):
    text: str


class StartEvalResponse(BaseModel):
    conversation_id: str
    messages: List[ReplyItem]


class EvalMessageResponse(BaseModel):
    messages: List[ReplyItem]


def upsert_shipment_from_tms(db: Session, ndr: Dict[str, Any], awb: str) -> Shipment:
    customer = ndr.get("customer") or {}
    address = ndr.get("address") or {}
    shipment = db.query(Shipment).filter(Shipment.awb == awb).first()
    if not shipment:
        shipment = Shipment(awb=awb, reason_code=ndr.get("reason_code") or "CUSTOMER_NOT_REACHABLE")
        db.add(shipment)

    shipment.ndr_id = ndr.get("ndr_id") or shipment.ndr_id
    shipment.brand = ndr.get("brand") or shipment.brand
    shipment.reason_code = ndr.get("reason_code") or shipment.reason_code
    shipment.courier_remark = ndr.get("courier_remark") or shipment.courier_remark
    shipment.attempt_no = int(ndr.get("attempt_no") or shipment.attempt_no or 1)
    shipment.attempted_at = ndr.get("attempted_at") or shipment.attempted_at
    shipment.payment_mode = ndr.get("payment_mode") or shipment.payment_mode or "COD"
    shipment.cod_amount = float(ndr.get("cod_amount") or shipment.cod_amount or 0.0)
    shipment.customer_name = customer.get("name") or shipment.customer_name
    shipment.customer_phone = customer.get("phone") or shipment.customer_phone
    shipment.preferred_language = customer.get("preferred_language") or shipment.preferred_language
    shipment.address_line1 = address.get("line1") or shipment.address_line1
    shipment.address_city = address.get("city") or shipment.address_city
    shipment.address_pincode = address.get("pincode") or shipment.address_pincode
    if shipment.status == "open":
        shipment.status = "contacted"
    db.commit()
    db.refresh(shipment)
    return shipment


@router.post("/conversations", response_model=StartEvalResponse)
async def start_eval_conversation(req: StartEvalRequest, db: Session = Depends(get_db)):
    _require_eval_enabled()
    client = TMSClient(api_key=req.tms_api_key)

    try:
        ndr = await client.get_ndr_by_awb(req.awb)
        if not ndr:
            ndr = await client.get_shipment(req.awb)
    except Exception as exc:
        logger.error("Failed reading TMS for awb=%s: %s", req.awb, type(exc).__name__)
        raise HTTPException(status_code=502, detail="Could not fetch shipment NDR from TMS")

    if not ndr:
        raise HTTPException(status_code=404, detail="AWB not found in TMS")

    shipment = upsert_shipment_from_tms(db, ndr, req.awb)
    conv_id = f"conv-{uuid.uuid4().hex[:12]}"
    opening_text, lang = build_opening_message(shipment)

    conv = Conversation(
        id=conv_id,
        awb=shipment.awb,
        source="eval",
        tms_api_key=req.tms_api_key,
        language=lang,
        state="closed" if shipment.opted_out else "awaiting_response",
    )
    db.add(conv)
    add_timeline_event(db, shipment.awb, "ndr_received", f"NDR loaded ({shipment.reason_code}, attempt {shipment.attempt_no})")
    add_timeline_event(db, shipment.awb, "conversation_started", f"Started conversation {conv_id} in {lang}")
    db.commit()

    if shipment.opted_out:
        return StartEvalResponse(conversation_id=conv_id, messages=[])

    db.add(Message(conversation_id=conv_id, role="agent", text=opening_text, masked_text=opening_text, language=lang))
    add_timeline_event(db, shipment.awb, "customer_contacted", f"Sent opening message ({lang})")
    db.commit()
    return StartEvalResponse(conversation_id=conv_id, messages=[ReplyItem(text=opening_text)])


@router.post("/conversations/{conv_id}/messages", response_model=EvalMessageResponse)
async def send_eval_message(conv_id: str, req: EvalMessageRequest, db: Session = Depends(get_db)):
    _require_eval_enabled()
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    shipment = db.query(Shipment).filter(Shipment.awb == conv.awb).first()
    if not shipment:
        raise HTTPException(status_code=404, detail="Shipment not found")

    replies = await handle_customer_message(db, conv, shipment, req.text)
    return EvalMessageResponse(messages=[ReplyItem(text=t) for t in replies])
