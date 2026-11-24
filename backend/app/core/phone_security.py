"""Synthetic-only phone normalization and keyed short-code verification."""

import hashlib
import hmac
import re
import secrets
import uuid

SYNTHETIC_PHONE = re.compile(r"\+447700900[0-9]{3}\Z")
NOT_OPEN = (
    "Text-message checks are not open yet. "
    "Only test numbers from +447700900000 to +447700900999 work for now."
)


def normalize_test_phone(value: str) -> str:
    if not re.fullmatch(r"[+0-9 ()-]{8,40}", value):
        raise ValueError(NOT_OPEN)
    normalized = re.sub(r"[ ()-]", "", value)
    if not SYNTHETIC_PHONE.fullmatch(normalized):
        raise ValueError(NOT_OPEN)
    return normalized


def new_phone_code() -> str:
    return f"{secrets.randbelow(100_000_000):08d}"


def phone_code_digest(
    key: str,
    challenge_id: uuid.UUID,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    phone: str,
    code: str,
) -> str:
    payload = f"dwellground-phone-v1:{challenge_id}:{user_id}:{session_id}:{phone}:{code}"
    return hmac.new(key.encode("ascii"), payload.encode("ascii"), hashlib.sha256).hexdigest()
