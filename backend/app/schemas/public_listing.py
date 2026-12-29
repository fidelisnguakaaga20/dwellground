"""Public listing fields: structured facts, plus the owner's two descriptions only when they
contain no contact details (decision 219); never the exact address or contact values."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.auth import EmptyInput
from app.schemas.listing_details import Amenity
from app.schemas.rental import Category, CostBreakdown
from app.schemas.street_facts import Fact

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
    contact_options: list[Literal["phone", "whatsapp"]]
    viewing_address_shared: bool  # the owner shares the exact address for confirmed viewings
    # Decision 219: left out when the text holds a phone number, email, handle or link.
    # Defaults keep index rows written before this change readable until their next check.
    description: str | None = None
    area_description: str | None = None
    # SRS-A-004: the owner's answered street questions (unchecked) and how many renters
    # who viewed agreed with each. Defaults keep index rows written before it readable.
    street: dict[Fact, str] = {}
    street_agreed: dict[Fact, int] = {}
    # Decision 243: worked out on each house-page read, never stored in the public index.
    owner_replies_quickly: bool = False


class PublicListingSummary(EmptyInput):
    id: uuid.UUID
    neighbourhood: str
    property_type: Literal["self_contained", "flat", "house"]
    bedrooms: int | None
    furnishing: Literal["unfurnished", "semi_furnished", "furnished"] | None
    rent_amount_kobo: int | None
    rent_period: Literal["month", "year"] | None
    annual_equivalent_rent_kobo: int | None
    total_mandatory_move_in_kobo: int | None
    available_from: date | None
    availability_confirmed_on: date
    checks: list[PublicCheck]
    photo_id: uuid.UUID | None
    # Decision 218: card details already public on the listing page.
    bathrooms: int | None
    water_supply: Amenity
    electricity_connection: Amenity
    photo_count: int


class PublicListingPage(EmptyInput):
    items: list[PublicListingSummary]
    page: int
    has_more: bool
    complete: bool  # false when more candidates existed than one search scans
    area_supported: bool  # false for an area outside the current approved pilot


class AreaRentals(EmptyInput):
    """Counts over one area's currently public houses (decision 222); owners' answers only."""

    area_id: uuid.UUID
    houses: int
    lowest_annual_rent_kobo: int | None
    water_present: int  # houses whose owner says there is a water supply
    electricity_present: int
    # SRS-A-004 street answers: houses whose owner answered, and those answering yes.
    road_answered: int
    road_tarred: int
    water_source_answered: int
    borehole: int
    flooding_answered: int
    flooding_seen: int  # water collects on the street often or sometimes


class AreaRentalList(EmptyInput):
    items: list[AreaRentals]


class SearchFilters(BaseModel):
    """Query filters; money is whole naira. Unknown parameters are ignored by FastAPI."""

    area: uuid.UUID | None = None
    property_type: Literal["self_contained", "flat", "house"] | None = None
    min_bedrooms: int | None = Field(None, ge=0, le=20)
    furnishing: Literal["unfurnished", "semi_furnished", "furnished"] | None = None
    max_annual_rent: int | None = Field(None, ge=1, le=10_000_000_000)
    max_move_in: int | None = Field(None, ge=1, le=10_000_000_000)
    available_by: date | None = None
    sort: Literal["newest", "move_in"] = "newest"


class SavedListingItem(EmptyInput):
    property_id: uuid.UUID
    saved_at: datetime
    listing: PublicListingSummary | None  # None once the listing is no longer published


class SavedListingList(EmptyInput):
    items: list[SavedListingItem]
    limit: int
