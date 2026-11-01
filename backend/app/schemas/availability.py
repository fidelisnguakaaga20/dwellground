"""Explicit owner DTOs; no client-controlled confirmation clock or publication."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput

DeclaredState = Literal["available", "pending", "rented", "withdrawn"]


class AvailabilitySave(EmptyInput):
    state: DeclaredState
    expected_version: int = Field(ge=0, strict=True)
    expected_property_version: int = Field(ge=1, strict=True)
    expected_offer_version: int = Field(ge=1, strict=True)


class AvailabilityDetail(EmptyInput):
    property_id: uuid.UUID
    offer_id: uuid.UUID | None
    property_version: int
    offer_version: int | None
    version: int
    state: DeclaredState | Literal["unknown"]
    effective_state: DeclaredState | Literal["unknown"]
    fresh: bool
    reason: Literal["not_confirmed", "current", "expired", "changed", "archived", "not_available"]
    declared_at: datetime | None
    expires_at: datetime | None
    server_time: datetime
    can_update: bool
