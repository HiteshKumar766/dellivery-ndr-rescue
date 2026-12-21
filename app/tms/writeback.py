import re
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.db.models import Shipment, TimelineEvent, WritebackLog, utcnow
from app.tms.client import TMSClient, make_idempotency_key

logger = logging.getLogger("writeback")

# Fixed IST offset so this works on Windows and Linux without extra tzdata packages
IST = timezone(timedelta(hours=5, minutes=30))
VALID_SLOTS = {"morning", "afternoon", "evening"}


def add_timeline_event(
    db: Session,
    awb: str,
    event_type: str,
    summary: str,
    payload: Optional[Dict[str, Any]] = None,
) -> TimelineEvent:
    ev = TimelineEvent(
        awb=awb,
        event_type=event_type,
        summary=summary,
        payload_json=json.dumps(payload, ensure_ascii=False) if payload else None,
    )
    db.add(ev)
    db.flush()
    return ev


def get_valid_reattempt_dates(now_utc: Optional[datetime] = None) -> List[Dict[str, Any]]:
    now_ist = (now_utc or datetime.now(timezone.utc)).astimezone(IST)
    today = now_ist.date()
    valid: List[Dict[str, Any]] = []
    for offset in range(0, 4):
        d = today + timedelta(days=offset)
        if d.weekday() == 6:  # Sunday excluded per client brief
            continue
        valid.append({
            "date": d.isoformat(),
            "weekday": d.strftime("%A"),
            "day_offset": offset,
        })
    return valid


def validate_reattempt_date(date_str: str, now_utc: Optional[datetime] = None) -> Tuple[bool, Optional[str]]:
    if not date_str:
        return False, "Missing delivery date."
    try:
        target = datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
    except ValueError:
        return False, "Date format must be YYYY-MM-DD."

    now_ist = (now_utc or datetime.now(timezone.utc)).astimezone(IST)
    today = now_ist.date()
    if target < today or target > today + timedelta(days=3):
        return False, "Date must be between today and 3 days ahead (IST)."
    if target.weekday() == 6:
        return False, "Deliveries are not available on Sunday."
    return True, None


def normalize_slot(slot):
    if not slot:
        return None
    s = str(slot).strip().lower()
    if s in ("morning", "afternoon", "evening"):
        return s
    tokens = set(re.findall(r"[a-z]+", s))
    if any(k in s for k in ("morn", "subah", "subha", "savere", "svere", "\u0938\u0941\u092c\u0939", "\u0938\u0935\u0947\u0930", "\u0b95\u0bbe\u0bb2\u0bc8")) or "am" in tokens:
        return "morning"
    if any(k in s for k in ("after", "noon", "dopahar", "dophar", "dopeher", "\u0926\u094b\u092a\u0939\u0930", "\u0bae\u0ba4\u0bbf\u0baf\u0bae\u0bcd")):
        return "afternoon"
    if any(k in s for k in ("even", "night", "shaam", "sham", "shyam", "raat", "\u0936\u093e\u092e", "\u0bae\u0bbe\u0bb2\u0bc8")) or "pm" in tokens:
        return "evening"
    return None

async def check_pincode_serviceability(
    db: Session,
    awb: str,
    pincode: str,
    tms_api_key: Optional[str] = None,
) -> Dict[str, Any]:
    client = TMSClient(api_key=tms_api_key)
    try:
        res = await client.check_pincode(pincode)
        payload = res.get("data") if isinstance(res.get("data"), dict) else res
        serviceable = True
        for key in ("serviceable", "is_serviceable", "deliverable", "valid", "available"):
            if key in payload:
                serviceable = bool(payload[key])
                break
        city = payload.get("city") or payload.get("district") or payload.get("state")
        result = {"serviceable": serviceable, "city": city, "pincode": pincode}
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            result = {"serviceable": False, "city": None, "pincode": pincode}
        else:
            raise

    add_timeline_event(
        db,
        awb,
        "pincode_checked" if result["serviceable"] else "pincode_rejected",
        f"Pincode {pincode} serviceable={result['serviceable']}",
        {"pincode": pincode, "serviceable": result["serviceable"], "city": result.get("city")},
    )
    db.commit()
    return result


async def execute_tms_writeback(
    db: Session,
    shipment: Shipment,
    action: str,
    payload: Dict[str, Any],
    tms_api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Idempotent TMS write-back with local deduplication + lost-response reconciliation."""
    normalized_action = "address" if action == "address_update" else action
    awb = shipment.awb
    idem_key = make_idempotency_key(awb, normalized_action, payload)

    existing = db.query(WritebackLog).filter(WritebackLog.idempotency_key == idem_key).first()
    if existing and existing.status in ("succeeded", "reconciled"):
        add_timeline_event(
            db,
            awb,
            "writeback_deduplicated",
            f"Skipped duplicate {normalized_action} write (already {existing.status})",
            {"action": normalized_action, "idempotency_key": idem_key},
        )
        db.commit()
        return {"ok": True, "deduplicated": True, "reconciled": existing.status == "reconciled"}

    if not existing:
        existing = WritebackLog(
            awb=awb,
            idempotency_key=idem_key,
            action=normalized_action,
            payload_json=json.dumps(payload, ensure_ascii=False),
            status="pending",
        )
        db.add(existing)
        db.commit()
        db.refresh(existing)

    # Log non-PII summary in timeline
    safe_summary = {
        "reattempt": f"Requested re-attempt for {payload.get('date')} ({payload.get('slot')})",
        "address": f"Updated delivery address (pincode {payload.get('pincode')})",
        "prepaid": "Switched payment mode to prepaid",
        "rto": f"Confirmed RTO ({payload.get('reason', 'customer_requested')})",
        "opt_out": "Registered permanent STOP opt-out",
    }.get(normalized_action, f"Executed {normalized_action}")

    add_timeline_event(
        db,
        awb,
        "tms_write_attempted",
        f"Attempting TMS write: {safe_summary}",
        {"action": normalized_action, "idempotency_key": idem_key},
    )
    db.commit()

    client = TMSClient(api_key=tms_api_key)
    try:
        if normalized_action == "reattempt":
            res = await client.schedule_reattempt(
                awb,
                payload["date"],
                payload["slot"],
                payload.get("note", "Customer confirmed via NDR chat"),
            )
        elif normalized_action == "address":
            res = await client.update_address(
                awb,
                payload["line1"],
                payload["landmark"],
                payload.get("city") or shipment.address_city or "",
                payload["pincode"],
            )
        elif normalized_action == "prepaid":
            res = await client.switch_to_prepaid(awb)
        elif normalized_action == "rto":
            res = await client.confirm_rto(awb, payload.get("reason", "customer_refused"))
        elif normalized_action == "opt_out":
            res = await client.opt_out(awb)
        else:
            raise ValueError(f"Unsupported TMS action: {normalized_action}")

        reconciled = bool(res.get("reconciled"))
        existing.status = "reconciled" if reconciled else "succeeded"
        existing.response_json = json.dumps({"ok": True, "reconciled": reconciled})
        existing.updated_at = utcnow()

        if normalized_action == "opt_out":
            shipment.opted_out = True
            shipment.status = "opted_out"
            shipment.outcome = "opt_out"
            shipment.resolved_at = utcnow()
        elif normalized_action == "rto":
            shipment.status = "rto_confirmed"
            shipment.outcome = "rto"
            shipment.resolved_at = utcnow()
        else:
            shipment.status = "resolved"
            shipment.outcome = action
            shipment.resolved_at = utcnow()
            if normalized_action == "address":
                shipment.address_line1 = payload["line1"]
                shipment.address_landmark = payload["landmark"]
                shipment.address_pincode = payload["pincode"]
                if payload.get("city"):
                    shipment.address_city = payload["city"]
            elif normalized_action == "prepaid":
                shipment.payment_mode = "PREPAID"

        add_timeline_event(
            db,
            awb,
            "tms_reconciled" if reconciled else "tms_write_verified",
            f"TMS verified: {safe_summary}",
            {"action": normalized_action, "idempotency_key": idem_key, "reconciled": reconciled},
        )
        db.commit()
        logger.info("TMS write %s ok for awb=%s (reconciled=%s)", normalized_action, awb, reconciled)
        return {"ok": True, "reconciled": reconciled, "deduplicated": False}

    except Exception as exc:
        existing.status = "failed"
        existing.response_json = json.dumps({"error": type(exc).__name__})
        existing.updated_at = utcnow()
        shipment.status = "escalated"
        add_timeline_event(
            db,
            awb,
            "tms_write_failed",
            f"TMS write failed for {normalized_action}: {type(exc).__name__}",
            {"action": normalized_action, "idempotency_key": idem_key},
        )
        db.commit()
        logger.error("TMS write %s failed for awb=%s: %s", normalized_action, awb, type(exc).__name__)
        return {"ok": False, "error": type(exc).__name__}
