"""Notice shapes: fixed sentences and in-app links only; never names, text or contact values."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput

Kind = Literal[
    "enquiry_message",
    "viewing_requested",
    "viewing_updated",
    "viewing_reminder",
    "report_closed",
    "listing_suspended",
    "house_alert",
    "enquiry_waiting",
    "saved_gone",
    "saved_new_rent",
]


class NoticeView(EmptyInput):
    id: uuid.UUID
    kind: Kind
    text: str
    link: str
    created_at: datetime
    read: bool


class NoticeList(EmptyInput):
    items: list[NoticeView]
    unread: int


class NoticeRead(EmptyInput):
    """Marks every notice up to this one as read; later arrivals stay unread."""

    up_to: uuid.UUID


class PreferenceView(EmptyInput):
    email: bool
    sms: bool
    email_available: bool  # the account has a confirmed email address
    sms_available: bool  # the account has a confirmed phone number
    version: int


class PreferenceChange(EmptyInput):
    email: bool
    sms: bool
    expected_version: int = Field(ge=0, le=1000)


class DeliveryView(EmptyInput):
    id: uuid.UUID
    kind: Kind
    channel: Literal["email", "sms"]
    state: Literal["pending", "sending", "sent", "failed", "cancelled"]
    attempts: int
    manual_retries: int
    last_error: str | None
    account_name: str
    created_at: datetime
    updated_at: datetime
    next_attempt_at: datetime
    can_retry: bool


class DeliveryList(EmptyInput):
    items: list[DeliveryView]
    failed: int
    pending: int


class DeliveryRetry(EmptyInput):
    expected_manual_retries: int = Field(ge=0, le=3)
