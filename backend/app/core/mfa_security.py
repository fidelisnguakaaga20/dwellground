"""Maintained TOTP implementation and authenticated encryption; never log secrets."""

import re
import time

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from app.core.config import Settings

MFA_CODE_PATTERN = re.compile(r"(?:[0-9]{6}|[0-9a-f]{32})\Z")


def cipher(settings: Settings) -> Fernet:
    if settings.mfa_encryption_key is None:
        raise HTTPException(503, "The staff authentication service is temporarily unavailable.")
    return Fernet(settings.mfa_encryption_key.get_secret_value().encode("ascii"))


def decrypt_secret(settings: Settings, ciphertext: str) -> str:
    try:
        return cipher(settings).decrypt(ciphertext.encode("ascii")).decode("ascii")
    except InvalidToken, ValueError, UnicodeError:
        raise HTTPException(
            503, "The staff authentication service is temporarily unavailable."
        ) from None


def accepted_counter(secret: str, code: str, last_counter: int | None) -> int | None:
    if not re.fullmatch(r"[0-9]{6}", code):
        return None
    counter = int(time.time() // 30)
    totp = pyotp.TOTP(secret)
    for candidate in range(counter - 1, counter + 2):
        if (last_counter is None or candidate > last_counter) and totp.verify(
            code, for_time=candidate * 30
        ):
            return candidate
    return None
