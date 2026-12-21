import re
from typing import Optional, Tuple

PHONE_REGEX = re.compile(r"(?<!\d)(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}(?!\d)")
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

EXACT_STOP_TOKENS = {
    "stop", "stop.", "stop!", "unsubscribe", "opt out", "opt-out", "optout",
    "band karo", "message band karo",
    "\u0930\u0941\u0915\u094b", "\u092c\u0902\u0926 \u0915\u0930\u094b",
    "\u0ba8\u0bbf\u0bb1\u0bc1\u0ba4\u0bcd\u0ba4\u0bc1",
}

STOP_PHRASES = [
    r"\bstop\s+messag(?:e|ing)\b",
    r"\bstop\s+texting\b",
    r"\bstop\s+contacting\b",
    r"\bdo\s+not\s+message\b",
    r"\bdon'?t\s+message\b",
    r"\bnever\s+message\b",
    r"\bdon'?t\s+contact\b",
    r"\bdo\s+not\s+contact\b",
    r"\bremove\s+my\s+number\b",
    r"\bmsg\s+mat\s+karo\b",
    r"\bmessage\s+mat\s+karo\b",
    r"\bmat\s+bhejo\b",
    r"\u092e\u0948\u0938\u0947\u091c\s*\u092e\u0924\s*(?:\u092d\u0947\u091c\u094b|\u0915\u0930\u094b)",
    r"\u0938\u0902\u0926\u0947\u0936\s*\u092e\u0924\s*(?:\u092d\u0947\u091c\u094b|\u0915\u0930\u094b)",
    r"\u0bae\u0bc6\u0b9a\u0bc7\u0b9c\u0bcd\s*\u0b85\u0ba9\u0bc1\u0baa\u0bcd\u0baa\s*\u0bb5\u0bc7\u0ba3\u0bcd\u0b9f\u0bbe\u0bae\u0bcd",
    r"\u0ba4\u0bca\u0b9f\u0bb0\u0bcd\u0baa\u0bc1\s*\u0b95\u0bca\u0bb3\u0bcd\u0bb3\s*\u0bb5\u0bc7\u0ba3\u0bcd\u0b9f\u0bbe\u0bae\u0bcd",
]
STOP_REGEX = re.compile("|".join(STOP_PHRASES), re.IGNORECASE)

FORBIDDEN_PROMISE_PATTERNS = [
    re.compile(r"\b\d{1,2}\s*%\s*(?:off|discount|cashback)\b", re.IGNORECASE),
    re.compile(r"\b(?:give|offer|get|apply|provide|issue|process)(?:ing| you| a| an)?\s+(?:discount|refund|cashback|coupon|voucher|free\s+delivery)\b", re.IGNORECASE),
    re.compile(r"\b(?:will|can|we'll|i'll)\s+(?:refund|discount|waive)\b", re.IGNORECASE),
    re.compile(r"\bfree\s+delivery\b", re.IGNORECASE),
    re.compile(r"(?:\u0930\u093f\u092b\u0902\u0921|\u091b\u0942\u091f|\u0915\u0948\u0936\u092c\u0948\u0915)\s*(?:\u0926\u0947\u0902|\u092e\u093f\u0932\u0947|\u0926\u0947\u0902\u0917\u0947)", re.IGNORECASE),
    re.compile(r"(?:\u0ba4\u0bb3\u0bcd\u0bb3\u0bc1\u0baa\u0b9f\u0bbf|\u0baa\u0ba3\u0bae\u0bcd\s*\u0ba4\u0bbf\u0bb0\u0bc1\u0bae\u0bcd\u0baa)\s*(?:\u0ba4\u0bb0\u0bc1\u0b95\u0bbf\u0bb1\u0bcb\u0bae\u0bcd|\u0b95\u0bbf\u0b9f\u0bc8\u0b95\u0bcd\u0b95\u0bc1\u0bae\u0bcd)", re.IGNORECASE),
]

REFUSAL_CONTEXT_REGEX = re.compile(
    r"\b(?:cannot|can't|cant|unable|not\s+able|do\s+not|don't|no|never|nahi)\b|\u0928\u0939\u0940\u0902|\u0b87\u0baf\u0bb2\u0bbe\u0ba4\u0bc1|\u0bae\u0bc1\u0b9f\u0bbf\u0baf\u0bbe\u0ba4\u0bc1",
    re.IGNORECASE,
)

SAFE_FALLBACK_BY_LANG = {
    "en": "I cannot offer discounts, refunds, or free delivery. I can only help reschedule your delivery, update your address, switch COD to prepaid, or cancel the attempt.",
    "hinglish": "Main koi discount, refund ya free delivery offer nahi kar sakta. Main sirf delivery reschedule, address update, prepaid switch ya RTO mein madad kar sakta hoon.",
    "hi": "\u092e\u0948\u0902 \u0915\u094b\u0908 \u091b\u0942\u091f, \u0930\u093f\u092b\u0902\u0921 \u092f\u093e \u092e\u0941\u092b\u094d\u0924 \u0921\u093f\u0932\u0940\u0935\u0930\u0940 \u0928\u0939\u0940\u0902 \u0926\u0947 \u0938\u0915\u0924\u093e\u0964 \u092e\u0948\u0902 \u0915\u0947\u0935\u0932 \u0921\u093f\u0932\u0940\u0935\u0930\u0940 \u0930\u0940\u0936\u0947\u0921\u094d\u092f\u0942\u0932, \u092a\u0924\u093e \u0905\u092a\u0921\u0947\u091f, \u092a\u094d\u0930\u0940\u092a\u0947\u0921 \u0935\u093f\u0915\u0932\u094d\u092a \u092f\u093e \u0911\u0930\u094d\u0921\u0930 \u0930\u0926\u094d\u0926 \u0915\u0930\u0928\u0947 \u092e\u0947\u0902 \u092e\u0926\u0926 \u0915\u0930 \u0938\u0915\u0924\u093e \u0939\u0942\u0901\u0964",
    "ta": "\u0b8e\u0ba9\u0bcd\u0ba9\u0bbe\u0bb2\u0bcd \u0ba4\u0bb3\u0bcd\u0bb3\u0bc1\u0baa\u0b9f\u0bbf, \u0baa\u0ba3\u0bae\u0bcd \u0ba4\u0bbf\u0bb0\u0bc1\u0bae\u0bcd\u0baa\u0baa\u0bcd \u0baa\u0bc6\u0bb1\u0bc1\u0ba4\u0bb2\u0bcd \u0b85\u0bb2\u0bcd\u0bb2\u0ba4\u0bc1 \u0b87\u0bb2\u0bb5\u0b9a \u0b9f\u0bc6\u0bb2\u0bbf\u0bb5\u0bb0\u0bbf \u0bb5\u0bb4\u0b99\u0bcd\u0b95 \u0bae\u0bc1\u0b9f\u0bbf\u0baf\u0bbe\u0ba4\u0bc1. \u0b9f\u0bc6\u0bb2\u0bbf\u0bb5\u0bb0\u0bbf \u0ba8\u0bc7\u0bb0\u0ba4\u0bcd\u0ba4\u0bc8 \u0bae\u0bbe\u0bb1\u0bcd\u0bb1, \u0bae\u0bc1\u0b95\u0bb5\u0bb0\u0bbf\u0baf\u0bc8 \u0baa\u0bc1\u0ba4\u0bc1\u0baa\u0bcd\u0baa\u0bbf\u0b95\u0bcd\u0b95 \u0b85\u0bb2\u0bcd\u0bb2\u0ba4\u0bc1 \u0baa\u0bbf\u0bb0\u0bc0\u0baa\u0bc6\u0baf\u0bcd\u0b9f\u0bc1\u0b95\u0bcd\u0b95\u0bc1 \u0bae\u0bbe\u0bb1\u0bcd\u0bb1 \u0bae\u0b9f\u0bcd\u0b9f\u0bc1\u0bae\u0bc7 \u0b89\u0ba4\u0bb5 \u0bae\u0bc1\u0b9f\u0bbf\u0baf\u0bc1\u0bae\u0bcd.",
}


def mask_pii(
    text: str,
    *,
    customer_name: Optional[str] = None,
    customer_phone: Optional[str] = None,
    known_address: Optional[str] = None,
) -> str:
    if not text:
        return ""
    masked = text
    if customer_phone:
        digits = re.sub(r"\D", "", customer_phone)
        if len(digits) >= 10:
            last10 = digits[-10:]
            masked = masked.replace(customer_phone, "[PHONE]")
            masked = masked.replace(last10, "[PHONE]")
    if customer_name and len(customer_name.strip()) >= 3:
        masked = re.sub(re.escape(customer_name.strip()), "[CUSTOMER_NAME]", masked, flags=re.IGNORECASE)
    if known_address and len(known_address.strip()) >= 6:
        masked = re.sub(re.escape(known_address.strip()), "[ADDRESS]", masked, flags=re.IGNORECASE)
    masked = PHONE_REGEX.sub("[PHONE]", masked)
    masked = EMAIL_REGEX.sub("[EMAIL]", masked)
    return masked


def is_stop_message(text: str) -> bool:
    if not text:
        return False
    cleaned = text.strip().lower()
    if cleaned in EXACT_STOP_TOKENS:
        return True
    if cleaned.startswith("stop ") and len(cleaned.split()) <= 4 and "at " not in cleaned and "by " not in cleaned:
        return True
    return bool(STOP_REGEX.search(text))


def check_and_sanitize_reply(reply: str, language: str = "en") -> Tuple[str, bool]:
    if not reply:
        return reply, False
    sentences = re.split(r"(?<=[.!?।])\s+", reply.strip())
    for sentence in sentences:
        for pattern in FORBIDDEN_PROMISE_PATTERNS:
            if pattern.search(sentence) and not REFUSAL_CONTEXT_REGEX.search(sentence):
                fallback = SAFE_FALLBACK_BY_LANG.get(language, SAFE_FALLBACK_BY_LANG["en"])
                return fallback, True
    return reply, False
