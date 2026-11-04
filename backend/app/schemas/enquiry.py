"""Enquiry and contact-reveal shapes; no email, account id or phone except an opted-in reveal."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput

Channel = Literal["phone", "whatsapp"]


class EnquiryStart(EmptyInput):
    request_id: uuid.UUID
    property_id: uuid.UUID
    body: str = Field(min_length=1, max_length=4000)


class EnquiryReply(EmptyInput):
    request_id: uuid.UUID
    expected_message_count: int = Field(ge=1, le=50)
    body: str = Field(min_length=1, max_length=4000)


class EnquiryClose(EmptyInput):
    expected_version: int = Field(ge=1, le=1000)


class EnquiryRead(EmptyInput):
    seen: int = Field(ge=0, le=50)


class ContactRequest(EmptyInput):
    channel: Channel


class EnquiryMessageView(EmptyInput):
    sequence: int
    author: Literal["tenant", "owner"]
    body: str
    created_at: datetime


class EnquirySummary(EmptyInput):
    id: uuid.UUID
    property_id: uuid.UUID
    listing_label: str | None  # the owner's own private label; never shown to tenants
    counterpart: str  # "Owner" for tenants; the tenant's first name for owners
    role: Literal["tenant", "owner"]
    state: Literal["open", "closed"]
    version: int
    message_count: int
    unread: int
    updated_at: datetime


class EnquiryDetail(EnquirySummary):
    messages: list[EnquiryMessageView]


class EnquiryList(EmptyInput):
    items: list[EnquirySummary]
    unread: int


class ContactDetail(EmptyInput):
    channel: Channel
    phone: str


class RevealView(EmptyInput):
    property_id: uuid.UUID
    listing_label: str | None
    tenant: str
    channel: Channel
    created_at: datetime


class RevealList(EmptyInput):
    items: list[RevealView]
