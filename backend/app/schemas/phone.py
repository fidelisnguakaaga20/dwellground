"""Own-account phone verification contracts. Codes and passwords are write-only."""

import re
from datetime import datetime

from pydantic import BaseModel, Field, SecretStr, field_validator

from app.core.phone_security import normalize_phone
from app.schemas.auth import Credentials, EmptyInput


class PhoneRequestInput(EmptyInput):
    phone: str = Field(min_length=8, max_length=40)
    # None: use a fresh Google confirmation instead (SRS-A-002).
    password: SecretStr | None = None

    @field_validator("phone")
    @classmethod
    def canonical_phone(cls, value: str) -> str:
        return normalize_phone(value)

    @field_validator("password")
    @classmethod
    def bounded_password(cls, value: SecretStr | None) -> SecretStr | None:
        return None if value is None else Credentials.bounded_password(value)


class PhoneConfirmInput(EmptyInput):
    code: SecretStr

    @field_validator("code")
    @classmethod
    def eight_digits(cls, value: SecretStr) -> SecretStr:
        if not re.fullmatch(r"[0-9]{8}", value.get_secret_value()):
            raise ValueError("Enter the eight-digit code from the text message.")
        return value


class PhoneStatus(BaseModel):
    verified_phone: str | None
    pending_phone: str | None
    expires_at: datetime | None
    attempts_remaining: int
    # Decision 213: whether real Nigerian numbers can get a text now.
    sms_available: bool = False
    # Decision 234: whether requesting a code will ask the person to confirm it is them.
    confirm_needed: bool = True
