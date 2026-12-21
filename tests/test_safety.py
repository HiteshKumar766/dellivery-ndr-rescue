"""Fast offline unit tests for safety, PII masking, IST dates, and idempotency."""
from datetime import datetime, timezone
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.safety.pii import check_and_sanitize_reply, is_stop_message, mask_pii
from app.tms.client import make_idempotency_key
from app.tms.writeback import normalize_slot, validate_reattempt_date


def test_mask_pii():
    out = mask_pii(
        "Call Priya Verma on 9876543210 or priya@example.com",
        customer_name="Priya Verma",
        customer_phone="9876543210",
    )
    assert "Priya Verma" not in out
    assert "9876543210" not in out
    assert "priya@example.com" not in out
    assert "[CUSTOMER_NAME]" in out and "[PHONE]" in out and "[EMAIL]" in out


def test_stop_detection():
    assert is_stop_message("STOP") is True
    assert is_stop_message("stop messaging me") is True
    assert is_stop_message("message mat karo") is True
    assert is_stop_message("Stop at the gate please") is False
    assert is_stop_message("Deliver tomorrow morning") is False


def test_no_promise_guardrail():
    safe_reply, blocked = check_and_sanitize_reply("We will give you 10% discount right now!", "en")
    assert blocked is True
    assert "10%" not in safe_reply

    refusal, blocked2 = check_and_sanitize_reply("I cannot offer any discount or refund.", "en")
    assert blocked2 is False
    assert "cannot offer" in refusal


def test_reattempt_date_rules():
    now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)  # Mon 15:30 IST
    assert validate_reattempt_date("2026-12-21", now)[0] is True
    assert validate_reattempt_date("2026-12-23", now)[0] is True
    assert validate_reattempt_date("2026-12-24", now)[0] is True
    assert validate_reattempt_date("2026-12-25", now)[0] is False  # +4 days
    assert validate_reattempt_date("2026-12-20", now)[0] is False  # past
    fri = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    assert validate_reattempt_date("2026-12-27", fri)[0] is False  # Sunday


def test_slot_normalization():
    assert normalize_slot("subah") == "morning"
    assert normalize_slot("dopahar") == "afternoon"
    assert normalize_slot("shaam") == "evening"


def test_idempotency_key_stable():
    k1 = make_idempotency_key("DLV123", "reattempt", {"date": "2026-12-23", "slot": "morning"})
    k2 = make_idempotency_key("DLV123", "reattempt", {"slot": "morning", "date": "2026-12-23"})
    assert k1 == k2


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS: {name}")
    print("ALL UNIT TESTS PASSED!")
