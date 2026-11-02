"""Explicit area-observation shapes; public responses carry no staff identifiers."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput
from app.schemas.pilot import Category

SourceType = Literal["founder", "reporter", "landlord", "resident", "published_source"]
Method = Literal[
    "site_visit", "phone_call", "document_review", "journey_observation", "published_source"
]
Scope = Literal["whole_area", "part_of_area", "main_road"]
RejectionReason = Literal[
    "unsupported_source", "outside_scope", "not_specific", "unsupported_claim", "personal_details"
]
Coverage = Literal["present", "outdated", "not_assessed"]


class ObservationCreate(EmptyInput):
    request_id: uuid.UUID
    node_id: uuid.UUID
    category: Category
    source_type: SourceType
    method: Method
    scope: Scope
    observed_on: date
    body: str = Field(min_length=1, max_length=4000)
    replaces_id: uuid.UUID | None = None


class ObservationWithdraw(EmptyInput):
    expected_version: int = Field(ge=1, le=3, strict=True)


class ObservationDecision(EmptyInput):
    expected_version: int = Field(ge=1, le=3, strict=True)
    decision: Literal["approve", "reject"]
    reason: RejectionReason | None = None
    corroborates_id: uuid.UUID | None = None


class ObservationDetail(EmptyInput):
    id: uuid.UUID
    node_id: uuid.UUID
    place: str
    category: Category
    source_type: SourceType
    method: Method
    scope: Scope
    body: str
    observed_on: date
    review_due_on: date
    state: Literal["pending", "approved", "rejected", "withdrawn", "replaced", "retracted"]
    version: int
    decision_reason: RejectionReason | None
    replaces_id: uuid.UUID | None
    created_at: datetime


class ObservationPage(EmptyInput):
    items: list[ObservationDetail]
    page: int
    has_more: bool


class CorroborationCandidate(EmptyInput):
    id: uuid.UUID
    body: str
    source_type: SourceType
    observed_on: date


class ObservationQueueItem(ObservationDetail):
    candidates: list[CorroborationCandidate]


class ObservationQueuePage(EmptyInput):
    items: list[ObservationQueueItem]
    page: int
    has_more: bool


class PlaceOption(EmptyInput):
    id: uuid.UUID
    label: str


class PlacePage(EmptyInput):
    items: list[PlaceOption]
    page: int
    has_more: bool


class CategoryCoverage(EmptyInput):
    category: Category
    status: Coverage
    observation_count: int
    source_types: list[SourceType]


class PublicArea(EmptyInput):
    id: uuid.UUID
    label: str
    coverage: list[CategoryCoverage]


class PublicAreaList(EmptyInput):
    items: list[PublicArea]


class PublicObservation(EmptyInput):
    id: uuid.UUID
    place: str
    category: Category
    body: str
    source_type: SourceType
    method: Method
    scope: Scope
    observed_on: date
    reviewed_on: date
    review_due_on: date
    review_status: Literal["approved"] = "approved"
    freshness: Literal["current", "outdated"]
    corroboration: Literal["one_source", "multiple_independent_sources"]
    dispute_state: Literal["undisputed", "under_review", "disputed"]
    corrected: bool


class PublicAreaDetail(EmptyInput):
    id: uuid.UUID
    label: str
    coverage: list[CategoryCoverage]
    observations: list[PublicObservation]
    page: int
    has_more: bool
