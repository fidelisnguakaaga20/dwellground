"""Strict staff setup contracts. Setup secrets are disclosed only during setup."""

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, SecretStr, field_validator

from app.core.auth_security import TOKEN_PATTERN
from app.schemas.auth import Credentials, CurrentUser, EmptyInput


class EnrollmentStart(Credentials):
    bootstrap_token: SecretStr

    @field_validator("bootstrap_token")
    @classmethod
    def token_format(cls, value: SecretStr) -> SecretStr:
        if not TOKEN_PATTERN.fullmatch(value.get_secret_value()):
            raise ValueError("Enter the activation token from your local staff invitation.")
        return value


class EnrollmentConfirm(EmptyInput):
    enrollment_id: uuid.UUID
    code: SecretStr

    @field_validator("code")
    @classmethod
    def totp_format(cls, value: SecretStr) -> SecretStr:
        if not re.fullmatch(r"[0-9]{6}", value.get_secret_value()):
            raise ValueError("Enter a six-digit authenticator code.")
        return value


class EnrollmentSetup(BaseModel):
    enrollment_id: uuid.UUID
    secret: str
    provisioning_uri: str
    expires_at: datetime


class EnrollmentResult(BaseModel):
    account: CurrentUser
    backup_codes: list[str]


class SecurityStatus(BaseModel):
    roles: list[str]
    permissions: list[str]
    staff_mfa: bool


class AuditItem(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    action: str
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditItem]
    page: int
    page_size: int
