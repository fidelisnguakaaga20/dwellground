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


# Nigerian mobile numbers (decision 213): +234 followed by 10 digits starting 70, 71, 80, 81,
# 90 or 91. Local forms (0803 123 4567) and 234... are accepted and stored as +234...
NIGERIAN_MOBILE = re.compile(r"\+234[789][01][0-9]{8}\Z")
INVALID = "Enter a Nigerian mobile number, for example 0803 123 4567."


def is_test_phone(value: str) -> bool:
    return SYNTHETIC_PHONE.fullmatch(value) is not None


def normalize_phone(value: str) -> str:
    """A Nigerian mobile or a made-up test number, in +country form."""
    if not re.fullmatch(r"[+0-9 ()-]{8,40}", value):
        raise ValueError(INVALID)
    number = re.sub(r"[ ()-]", "", value)
    if number.startswith("0") and len(number) == 11:
        number = "+234" + number[1:]
    elif number.startswith("234"):
        number = "+" + number
    if is_test_phone(number) or NIGERIAN_MOBILE.fullmatch(number):
        return number
    raise ValueError(INVALID)


CODE_DIGITS = 6


def new_phone_code() -> str:
    # 6 digits like banks and Google (decision 238): with 5 tries per code and the hourly
    # request limits, a guess succeeds about once in 200,000 codes.
    return f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"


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
