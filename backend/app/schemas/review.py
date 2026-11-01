"""Separate preliminary-submission checks from publication requirements."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput

ChangeReason = Literal[
    "property_details",
    "rental_terms",
    "cost_disclosures",
    "availability",
    "amenities",
    "sharing_choices",
]


class ChangeReasonDetail(EmptyInput):
    code: ChangeReason
    label: str
    guidance: str


class ChangeRequestSummary(EmptyInput):
    review_version: int
    is_latest_request: bool
    created_at: datetime
    reasons: list[ChangeReasonDetail]


class ReviewMutation(EmptyInput):
    expected_version: int = Field(ge=0, strict=True)
    expected_context: str = Field(pattern=r"^[0-9a-f]{64}$")


class ReviewCheck(EmptyInput):
    key: str
    label: str
    status: Literal["complete", "missing", "pending", "blocked"]
    issues: list[str]


RejectionReason = Literal["capacity", "unsupported_request", "duplicate_request"]


class RejectionReasonDetail(EmptyInput):
    code: RejectionReason
    label: str
    guidance: str


class RejectionInput(ReviewMutation):
    reason: RejectionReason


class RejectionSummary(EmptyInput):
    source_version: int
    decision_version: int
    is_current_request: bool
    created_at: datetime
    reason: RejectionReasonDetail


class ReviewDetail(EmptyInput):
    property_id: uuid.UUID
    version: int
    state: Literal["draft", "submitted", "rejected", "archived"]
    effective_state: Literal["draft", "submitted", "rejected", "archived", "changes_requested"]
    reason: Literal[
        "not_submitted",
        "current",
        "changed",
        "not_ready",
        "withdrawn",
        "archived",
        "changes_requested",
        "rejected",
    ]
    change_request: ChangeRequestSummary | None = None
    rejection: RejectionSummary | None = None
    context_digest: str
    ready_for_submission: bool
    can_submit: bool
    can_withdraw: bool
    publication_eligible: Literal[False] = False
    submission_checks: list[ReviewCheck]
    publication_checks: list[ReviewCheck]
    submitted_at: datetime | None
    submitted_property_version: int | None
    submitted_offer_version: int | None
    submitted_availability_version: int | None
    server_time: datetime
    availability_expires_at: datetime | None
