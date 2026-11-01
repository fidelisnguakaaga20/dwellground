"""Password hashing and browser-secret helpers; no JWT or plaintext persistence."""

import hashlib
import hmac
import re
import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, type=Type.ID)
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}\Z")


def new_session_secret() -> str:
    return secrets.token_urlsafe(32)


def secret_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def csrf_for_session(secret: str) -> str:
    return hmac.new(secret.encode("ascii"), b"dwellground-csrf-v1", hashlib.sha256).hexdigest()


def password_matches(encoded: str, password: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(encoded, password)
    except VerificationError, InvalidHashError:
        return False
