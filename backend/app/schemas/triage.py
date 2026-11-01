"""A whitelisted structured view: never identity/contact, address, free text or files."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.auth import EmptyInput
from app.schemas.listing_details import DetailsFields
from app.schemas.rental import CostBreakdown
from app.schemas.review import (
    ChangeReason,
    ChangeReasonDetail,
    ChangeRequestSummary,
    RejectionReasonDetail,
    ReviewCheck,
    ReviewMutation,
)


class CorrectionInput(ReviewMutation):
    reasons: list[ChangeReason] = Field(min_length=1, max_length=6)

    @field_validator("reasons")
    @classmethod
    def distinct(cls, values: list[ChangeReason]) -> list[ChangeReason]:
        if len(values) != len(set(values)):
            raise ValueError("Select each correction category once.")
        return values


class Candidate(EmptyInput):
    property_id: uuid.UUID
    review_version: int
    submitted_at: datetime


class CandidatePage(EmptyInput):
    items: list[Candidate]
    page: int
    page_size: int
    has_more: bool


class TriageFacts(EmptyInput):
    property_type: Literal["self_contained", "flat", "house"] | None
    bedrooms: int | None
    bathrooms: int | None
    furnishing: Literal["unfurnished", "semi_furnished", "furnished"] | None
    rent_amount_kobo: int | None
    rent_period: Literal["month", "year"] | None
    upfront_periods: int | None
    available_from: date | None
    costs: CostBreakdown | None
    amenities_and_choices: DetailsFields


class TriageDetail(EmptyInput):
    property_id: uuid.UUID
    review_version: int
    context_digest: str
    effective_state: Literal["draft", "submitted", "rejected", "archived", "changes_requested"]
    can_request_changes: bool
    can_reject: bool
    rejection_reason_options: list[RejectionReasonDetail]
    publication_eligible: Literal[False] = False
    server_time: datetime
    availability_expires_at: datetime | None
    submission_checks: list[ReviewCheck]
    publication_checks: list[ReviewCheck]
    change_request: ChangeRequestSummary | None
    reason_options: list[ChangeReasonDetail]
    facts: TriageFacts
