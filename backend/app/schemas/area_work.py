"""Reporter duties and private correction requests; no requester identity reaches staff."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput
from app.schemas.pilot import Category

AssignmentState = Literal["open", "completed", "cancelled"]
CorrectionReason = Literal[
    "incorrect", "outdated", "wrong_place", "personal_details", "unsupported_claim"
]
CorrectionState = Literal["pending", "under_review", "upheld", "dismissed", "superseded"]
DismissalReason = Literal["not_supported", "already_addressed", "not_relevant"]


class AssignmentCreate(EmptyInput):
    request_id: uuid.UUID
    assignee_id: uuid.UUID
    node_id: uuid.UUID
    category: Category
    due_on: date
    replaces_id: uuid.UUID | None = None


class AssignmentCancel(EmptyInput):
    expected_version: int = Field(ge=1, le=2, strict=True)


class AssignmentDetail(EmptyInput):
    id: uuid.UUID
    assignee_id: uuid.UUID
    node_id: uuid.UUID
    place: str
    category: Category
    replaces_id: uuid.UUID | None
    replaces_body: str | None
    due_on: date
    overdue: bool
    state: AssignmentState
    version: int


class AssignmentPage(EmptyInput):
    items: list[AssignmentDetail]
    page: int
    has_more: bool


class ReporterReference(EmptyInput):
    id: uuid.UUID


class ReporterPage(EmptyInput):
    items: list[ReporterReference]
    page: int
    has_more: bool


class CorrectionCreate(EmptyInput):
    request_id: uuid.UUID
    observation_id: uuid.UUID
    reason: CorrectionReason
    body: str = Field(min_length=1, max_length=4000)


class CorrectionDecision(EmptyInput):
    expected_version: int = Field(ge=1, le=3, strict=True)
    decision: Literal["review", "uphold", "dismiss"]
    dismissal_reason: DismissalReason | None = None
    retract: bool = False


class OwnCorrection(EmptyInput):
    id: uuid.UUID
    observation_id: uuid.UUID
    place: str
    category: Category
    reason: CorrectionReason
    body: str
    state: CorrectionState
    dismissal_reason: DismissalReason | None
    created_at: datetime


class OwnCorrectionPage(EmptyInput):
    items: list[OwnCorrection]
    page: int
    has_more: bool


class StaffCorrection(EmptyInput):
    id: uuid.UUID
    observation_id: uuid.UUID
    node_id: uuid.UUID
    place: str
    category: Category
    note: str
    reason: CorrectionReason
    body: str
    state: CorrectionState
    version: int
    created_at: datetime


class StaffCorrectionPage(EmptyInput):
    items: list[StaffCorrection]
    page: int
    has_more: bool
