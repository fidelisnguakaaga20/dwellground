"""Publication decisions and read-time eligibility; reason codes only, no private values."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.auth import EmptyInput

Reason = Literal[
    "not_approved",
    "suspended",
    "owner",
    "review",
    "changed",
    "details",
    "photos",
    "checks",
    "coverage",
    "availability",
    "decision_unavailable",
]
SuspendReason = Literal["report_under_review", "evidence_concern", "policy_breach"]
State = Literal["not_approved", "published", "not_published", "suspended"]


class PublicationDecision(EmptyInput):
    expected_version: int = Field(ge=0, le=1000, strict=True)
    decision: Literal["approve", "suspend"]
    expected_review_version: int | None = Field(default=None, ge=1, strict=True)
    expected_context: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    suspend_reason: SuspendReason | None = None

    @model_validator(mode="after")
    def matching_fields(self):
        approve = self.decision == "approve"
        if (
            approve != (self.expected_review_version is not None)
            or approve != (self.expected_context is not None)
            or approve == (self.suspend_reason is not None)
        ):
            raise ValueError(
                "Approval names the exact review version and context; suspension needs a reason."
            )
        return self


class PublicationStatus(EmptyInput):
    property_id: uuid.UUID
    state: State
    reasons: list[Reason]
    approved_at: datetime | None
    suspend_reason: SuspendReason | None
    server_time: datetime


class PublicationReview(PublicationStatus):
    version: int
    review_version: int | None
    context_digest: str | None
    approval_blockers: list[Reason]
    can_approve: bool
    can_suspend: bool
    real_publication_enabled: Literal[False] = False
