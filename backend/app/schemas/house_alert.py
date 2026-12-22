"""New-house alerts for renters (decision 228)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput

AlertType = Literal["self_contained", "flat", "house"]


class HouseAlertInput(EmptyInput):
    area_id: uuid.UUID | None = None
    property_type: AlertType | None = None
    # Whole naira a year, as in the search form.
    max_annual_rent: int | None = Field(default=None, ge=1, le=1_000_000_000_000)


class HouseAlertView(EmptyInput):
    id: uuid.UUID
    area_id: uuid.UUID | None
    area: str | None
    property_type: AlertType | None
    max_annual_rent_kobo: int | None
    created_at: datetime
    expires_at: datetime


class HouseAlertList(EmptyInput):
    items: list[HouseAlertView]
    limit: int
