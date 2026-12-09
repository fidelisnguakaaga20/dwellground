"""Owners' street answers and renters' checks (SRS-A-004). "unknown" means "Not sure"."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput

Fact = Literal[
    "road",
    "car_access",
    "transport_stop",
    "market",
    "water_source",
    "power",
    "prepaid_meter",
    "street_flooding",
]


class StreetAnswers(EmptyInput):
    road: Literal["unknown", "tarred_good", "tarred_bad", "untarred"]
    car_access: Literal["unknown", "all_year", "dry_season", "no"]
    transport_stop: Literal["unknown", "on_street", "short_walk", "far"]
    market: Literal["unknown", "short_walk", "far"]
    water_source: Literal["unknown", "borehole", "well", "public_tap", "vendor", "none"]
    power: Literal["unknown", "mostly_on", "on_and_off", "mostly_off"]
    prepaid_meter: Literal["unknown", "yes", "no"]
    street_flooding: Literal["unknown", "often", "sometimes", "not_seen"]


class StreetSave(StreetAnswers):
    expected_version: int = Field(ge=0, strict=True)
    expected_property_version: int = Field(ge=1, strict=True)


class StreetDetail(StreetAnswers):
    property_id: uuid.UUID
    version: int
    property_version: int
    can_update: bool
    agreed: dict[Fact, int]  # renters who viewed and said the current answer is right
    disputed: list[Fact]  # current answers a renter who viewed said were wrong; never who


class StreetVerdict(EmptyInput):
    fact: Fact
    answer: str = Field(max_length=12)  # the owner's answer the renter saw
    right: bool = Field(strict=True)


class StreetCheckInput(EmptyInput):
    verdicts: list[StreetVerdict] = Field(min_length=1, max_length=8)


class StreetCheckStatus(EmptyInput):
    answers: dict[Fact, str]  # the owner's current answers, answered questions only
    given: dict[Fact, bool]  # this renter's own checks of the current answers
    can_give: bool


class StaffDisputedAnswer(EmptyInput):
    property_id: uuid.UUID
    fact: Fact
    answer: str
    created_at: datetime
