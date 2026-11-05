"""Staff administration contracts (F28). Tokens and credentials never appear here."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.auth import EmailInput, EmptyInput

Role = Literal["administrator", "property_verifier", "field_reporter"]
Reason = Literal[
    "new_staff", "role_change", "lost_device", "security_review", "policy_review", "left_team"
]


class StaffInviteInput(EmailInput):
    full_name: str = Field(min_length=2, max_length=100)
    role: Role
    request_id: uuid.UUID

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2 or any(ord(character) < 32 for character in cleaned):
            raise ValueError(
                "Enter a name between 2 and 100 characters without control characters."
            )
        return cleaned


class StaffChange(EmptyInput):
    action: Literal["resend_invite", "change_role", "suspend", "reactivate", "reset_mfa"]
    reason: Reason
    expected_version: int = Field(ge=0, strict=True)
    request_id: uuid.UUID
    role: Role | None = None


class OpenWork(EmptyInput):
    verification: int
    area: int
    reports: int


class StaffAccount(EmptyInput):
    id: uuid.UUID
    full_name: str
    email: str
    role: Role
    status: Literal["active", "suspended", "closed"]
    setup: Literal["complete", "invited", "expired"]
    invite_expires_at: datetime | None
    last_sign_in_at: datetime | None
    open_work: OpenWork
    version: int


class StaffList(EmptyInput):
    items: list[StaffAccount]


class StaffEventView(EmptyInput):
    action: str
    reason: str
    previous_role: str | None
    role: str
    actor_name: str
    version: int
    created_at: datetime


class StaffEvents(EmptyInput):
    items: list[StaffEventView]
