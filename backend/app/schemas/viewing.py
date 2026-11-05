"""Viewing shapes; no email, phone or account id; the address only via its own logged call."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput

Side = Literal["tenant", "owner"]
State = Literal[
    "requested",
    "proposed",
    "confirmed",
    "declined",
    "cancelled",
    "completed",
    "no_show",
    "expired",  # read-time only: an unconfirmed time that has passed
]
Action = Literal["propose", "confirm", "decline", "cancel", "attended", "not_attended"]


class ViewingStart(EmptyInput):
    request_id: uuid.UUID
    property_id: uuid.UUID
    starts_at: datetime


class ViewingChange(EmptyInput):
    expected_version: int = Field(ge=1, le=200)


class ViewingPropose(ViewingChange):
    starts_at: datetime


class ViewingOutcome(ViewingChange):
    attended: bool


class ViewingEventView(EmptyInput):
    sequence: int
    actor: Side
    action: str
    starts_at: datetime
    created_at: datetime


class ViewingSummary(EmptyInput):
    id: uuid.UUID
    property_id: uuid.UUID
    listing_label: str | None  # the owner's own private label; never shown to tenants
    counterpart: str  # "Owner" for tenants; the tenant's first name for owners
    role: Side
    state: State
    starts_at: datetime
    proposed_by: Side
    version: int
    actions: list[Action]  # what this participant may do right now
    needs_response: bool
    updated_at: datetime


class ViewingDetail(ViewingSummary):
    address_shared: bool  # the owner opted to share the exact address for viewings
    address_available: bool  # the tenant may fetch the address now
    address_views: list[datetime]  # shown to the owner only
    events: list[ViewingEventView]


class ViewingList(EmptyInput):
    items: list[ViewingSummary]
    needs_response: int


class ViewingAddress(EmptyInput):
    address: str
