"""Public listing fields: structured and reviewed only; never owner free text or contacts."""

import uuid
from datetime import date
from typing import Literal

from app.schemas.auth import EmptyInput
from app.schemas.listing_details import Amenity
from app.schemas.rental import Category, CostBreakdown

Check = Literal["identity", "letting_authority", "photo_location", "property_visit"]


class PublicCharge(EmptyInput):
    category: Category
    amount_kobo: int | None
    currency: Literal["NGN"] = "NGN"
    mandatory: bool
    refundability: Literal["non_refundable", "refundable"] | None
    frequency: Literal["once", "monthly", "yearly"] | None
    due_before_move_in_kobo: int | None


class PublicCheck(EmptyInput):
    category: Check
    checked_month: str  # YYYY-MM; month level only, to protect owner privacy


class PublicListing(EmptyInput):
    id: uuid.UUID
    neighbourhood: str
    property_type: Literal["self_contained", "flat", "house"]
    bedrooms: int | None
    bathrooms: int | None
    furnishing: Literal["unfurnished", "semi_furnished", "furnished"] | None
    water_supply: Amenity
    electricity_connection: Amenity
    parking: Amenity
    fenced_compound: Amenity
    security_presence: Amenity
    internet_connection: Amenity
    rent_amount_kobo: int | None
    rent_period: Literal["month", "year"] | None
    upfront_periods: int | None
    available_from: date | None
    charges: list[PublicCharge]
    costs: CostBreakdown
    photo_ids: list[uuid.UUID]
    checks: list[PublicCheck]
    availability_confirmed_on: date


class PublicListingSummary(EmptyInput):
    id: uuid.UUID
    neighbourhood: str
    property_type: Literal["self_contained", "flat", "house"]
    bedrooms: int | None
    rent_amount_kobo: int | None
    rent_period: Literal["month", "year"] | None
    total_mandatory_move_in_kobo: int | None
    photo_id: uuid.UUID | None


class PublicListingPage(EmptyInput):
    items: list[PublicListingSummary]
    page: int
    has_more: bool
