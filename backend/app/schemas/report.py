"""Report, outcome and feedback shapes; no email, phone, address or account id is ever returned."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput
from app.schemas.street_facts import StaffDisputedAnswer

Subject = Literal["listing", "enquiry", "viewing"]
Reason = Literal[
    "false_availability",
    "impersonation",
    "hidden_charges",
    "misleading_photos",
    "wrong_address",
    "suspicious_payment",
    "abusive_conduct",
    "unsafe_viewing",
]
ReportState = Literal["open", "reviewing", "resolved", "withdrawn"]
Resolution = Literal["action_taken", "no_breach_found", "not_enough_information"]
Context = Literal["enquiry", "viewing"]
OutcomeLabel = Literal[
    "not_reported",
    "tenant_reported",
    "owner_reported",
    "confirmed_by_both",
    "reviewed_confirmed",
    "reviewed_not_confirmed",
]


class ReportStart(EmptyInput):
    request_id: uuid.UUID
    subject: Subject
    subject_id: uuid.UUID
    reason: Reason
    note: str = Field(default="", max_length=4000)


class ReportChange(EmptyInput):
    expected_version: int = Field(ge=1, le=100)


class ReportSuspend(ReportChange):
    reason: Literal["report_under_review", "policy_breach"]


class ReportResolve(ReportChange):
    resolution: Resolution
    staff_note: str = Field(default="", max_length=2000)


class ReportView(EmptyInput):
    """What the reporter sees about their own report."""

    id: uuid.UUID
    subject: Subject
    property_id: uuid.UUID
    reason: Reason
    note: str
    state: ReportState
    resolution: Resolution | None
    version: int
    created_at: datetime
    updated_at: datetime


class ReportList(EmptyInput):
    items: list[ReportView]


class CaseEvent(EmptyInput):
    sequence: int
    actor: Literal["reporter", "administrator"]
    action: str
    detail: str | None
    staff_note: str | None
    created_at: datetime


class CaseView(EmptyInput):
    """What a moderating administrator sees: first names only, never contact values."""

    id: uuid.UUID
    subject: Subject
    property_id: uuid.UUID
    reporter_name: str
    reported_name: str
    reported_role: Literal["tenant", "owner"]
    reason: Reason
    note: str
    state: ReportState
    resolution: Resolution | None
    assigned_to_me: bool
    claimed: bool
    publication_state: str
    other_open_on_listing: int
    other_open_on_person: int
    version: int
    created_at: datetime
    events: list[CaseEvent]


class CaseList(EmptyInput):
    items: list[CaseView]


class OutcomeReport(EmptyInput):
    context: Context
    context_id: uuid.UUID
    rented: bool
    expected_version: int = Field(ge=0, le=100)


class OutcomeView(EmptyInput):
    id: uuid.UUID | None
    property_id: uuid.UUID
    role: Literal["tenant", "owner"]
    label: OutcomeLabel
    i_reported: bool
    locked: bool
    version: int


class OutcomeReview(EmptyInput):
    expected_version: int = Field(ge=1, le=100)
    confirmed: bool


class StaffOutcome(EmptyInput):
    id: uuid.UUID
    property_id: uuid.UUID
    tenant_name: str
    label: OutcomeLabel
    version: int
    updated_at: datetime


class StaffOutcomeList(EmptyInput):
    items: list[StaffOutcome]


class FeedbackInput(EmptyInput):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=2000)


class FeedbackView(EmptyInput):
    rating: int
    comment: str
    created_at: datetime


class FeedbackStatus(EmptyInput):
    mine: FeedbackView | None
    can_give: bool


class StaffFeedback(EmptyInput):
    viewing_id: uuid.UUID
    property_id: uuid.UUID
    author: Literal["tenant", "owner"]
    rating: int
    comment: str
    created_at: datetime


class StaffFeedbackList(EmptyInput):
    items: list[StaffFeedback]
    # SRS-A-004: renters who viewed said these current owner answers were wrong.
    disputed_answers: list[StaffDisputedAnswer] = []
