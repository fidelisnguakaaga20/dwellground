"""Bounded lifecycle commands and explicitly restricted administrative responses."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, SecretStr, field_validator

from app.schemas.auth import Credentials, EmptyInput


class ClosureInput(EmptyInput):
    password: SecretStr
    confirmation: Literal["CLOSE"]

    @field_validator("password")
    @classmethod
    def bounded_password(cls, value: SecretStr) -> SecretStr:
        return Credentials.bounded_password(value)


class StatusInput(EmptyInput):
    status: Literal["active", "suspended"]
    expected_version: int = Field(ge=0, strict=True)
    reason: Literal["security_review", "policy_review"]


class ManagedAccount(EmptyInput):
    id: uuid.UUID
    full_name: str
    email: str
    status: Literal["active", "suspended", "closed"]
    version: int
    closure_requested_at: datetime | None


class AccountPage(EmptyInput):
    items: list[ManagedAccount]
    page: int
    page_size: int
    has_more: bool


class LifecycleItem(EmptyInput):
    id: uuid.UUID
    actor_user_id: uuid.UUID
    user_id: uuid.UUID
    action: Literal["suspended", "reactivated", "closure_requested"]
    reason: Literal["security_review", "policy_review", "user_requested"]
    version: int
    created_at: datetime


class LifecyclePage(EmptyInput):
    items: list[LifecycleItem]
    page: int
    page_size: int
    has_more: bool
