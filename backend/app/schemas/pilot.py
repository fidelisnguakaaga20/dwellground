"""Restricted operating-decision metadata, never identity evidence."""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.auth import EmptyInput

Reference = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_-]{2,79}$", strict=True)]
PropertyType = Literal["self_contained", "flat", "house"]
Category = Literal[
    "road_access", "transport", "amenities", "water", "electricity", "drainage", "commuting"
]


class PilotValues(EmptyInput):
    state: Literal["draft", "approved", "withdrawn"]
    region_id: uuid.UUID | None = None
    neighborhood_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2)
    include_localities: bool = Field(default=False, strict=True)
    property_types: list[PropertyType] = Field(default_factory=list, max_length=3)
    information_categories: list[Category] = Field(default_factory=list, max_length=7)
    coverage_reference: Reference | None = None
    verification_reference: Reference | None = None
    responsibility_reference: Reference | None = None
    privacy_reference: Reference | None = None
    fct_confirmed: bool = Field(default=False, strict=True)
    operating_decision_confirmed: bool = Field(default=False, strict=True)
    valid_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None
    identity_days: int = Field(default=180, ge=1, le=180, strict=True)
    authority_days: int = Field(default=180, ge=1, le=180, strict=True)
    visit_days: int = Field(default=90, ge=1, le=90, strict=True)
    withdrawal_reason: Literal["capacity", "policy_change", "coverage_change"] | None = None

    @model_validator(mode="after")
    def decision_rules(self):
        for items in (self.neighborhood_ids, self.property_types, self.information_categories):
            if len(set(items)) != len(items):
                raise ValueError("Choose each area or category only once.")
        if (self.valid_from is None) != (self.valid_until is None):
            raise ValueError("Record both decision dates or leave both unknown.")
        if self.valid_from and self.valid_until <= self.valid_from:
            raise ValueError("The decision deadline must follow its effective date.")
        if self.valid_from is not None:
            self.valid_from = self.valid_from.astimezone(UTC)
            self.valid_until = self.valid_until.astimezone(UTC)
        if self.state == "approved" and not (
            self.region_id
            and len(self.neighborhood_ids) == 2
            and self.property_types
            and self.information_categories
            and self.coverage_reference
            and self.verification_reference
            and self.responsibility_reference
            and self.privacy_reference
            and self.fct_confirmed
            and self.operating_decision_confirmed
            and self.valid_from
            and self.valid_until
        ):
            raise ValueError(
                "Approval requires two areas, categories, dates and all operating decisions."
            )
        if (self.state == "withdrawn") != (self.withdrawal_reason is not None):
            raise ValueError("Record a structured reason only when withdrawing a decision.")
        self.neighborhood_ids.sort(key=str)
        self.property_types.sort()
        self.information_categories.sort()
        return self


class PilotSave(PilotValues):
    expected_version: int = Field(ge=0, le=1000000, strict=True)


class PilotDetail(EmptyInput):
    version: int
    decision: PilotValues | None
    effective_state: Literal["unknown", "draft", "scheduled", "approved", "expired", "withdrawn"]
    server_time: datetime
    recorded_at: datetime | None


class PilotHistory(EmptyInput):
    items: list[PilotDetail]
    page: int
    has_more: bool


class CoverageDetail(EmptyInput):
    version: int
    supported: bool
    reason: Literal[
        "unknown",
        "draft",
        "scheduled",
        "expired",
        "withdrawn",
        "area_unknown",
        "outside_coverage",
        "unsupported_type",
        "supported",
    ]
    server_time: datetime
    valid_until: datetime | None
    publication_eligible: Literal[False] = False
