"""Explicit unknown answers and strict opt-in choices. Never returns contact values."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput

Amenity = Literal["unknown", "present", "absent"]


class DetailsFields(EmptyInput):
    water_supply: Amenity
    electricity_connection: Amenity
    parking: Amenity
    fenced_compound: Amenity
    security_presence: Amenity
    internet_connection: Amenity
    share_phone: bool | None = Field(strict=True)
    share_whatsapp: bool | None = Field(strict=True)
    share_viewing_address: bool | None = Field(strict=True)


class DetailsSave(DetailsFields):
    expected_version: int = Field(ge=0, strict=True)
    expected_property_version: int = Field(ge=1, strict=True)


class DetailsDetail(DetailsFields):
    property_id: uuid.UUID
    version: int
    property_version: int
    updated_at: datetime | None
    can_update: bool
    complete: bool
    issues: list[str]
