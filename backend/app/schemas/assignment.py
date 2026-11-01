"""References and duty status only; no evidence or private identity data."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.auth import EmptyInput


class AssignmentMutation(EmptyInput):
    expected_version: int = Field(ge=0, strict=True)
    expected_review_version: int = Field(ge=1, strict=True)
    expected_context: str = Field(pattern="^[0-9a-f]{64}$")


class AssignmentCreate(AssignmentMutation):
    assignee_id: uuid.UUID
    due_at: AwareDatetime


class AssignmentResponse(AssignmentMutation):
    action: Literal["accepted", "declined"]
    reason: Literal["capacity", "conflict", "scheduling"] | None = None

    @model_validator(mode="after")
    def paired_reason(self):
        if (self.action == "declined") != (self.reason is not None):
            raise ValueError("Declining requires one structured reason; acceptance has no reason.")
        return self


class AssignmentDetail(EmptyInput):
    property_id: uuid.UUID
    version: int
    state: Literal["unassigned", "assigned", "accepted", "declined", "cancelled"]
    effective_state: Literal["unassigned", "assigned", "accepted", "declined", "cancelled", "stale"]
    assignee_id: uuid.UUID | None
    linked_review_version: int | None
    review_version: int
    context_digest: str
    can_assign: bool
    can_cancel: bool
    can_respond: bool
    server_time: datetime
    availability_expires_at: datetime | None
    updated_at: datetime | None
    due_at: datetime | None
    task_type: Literal["preliminary_verification"] = "preliminary_verification"
    findings_state: Literal["separate_checklist"] = "separate_checklist"
    review_result: Literal["not_reviewed"] = "not_reviewed"
    publication_eligible: Literal[False] = False


class AssignmentReference(EmptyInput):
    property_id: uuid.UUID
    version: int
    review_version: int
    updated_at: datetime


class AssignmentPage(EmptyInput):
    items: list[AssignmentReference]
    page: int
    has_more: bool
    can_assign: bool


class VerifierReference(EmptyInput):
    id: uuid.UUID


class VerifierPage(EmptyInput):
    items: list[VerifierReference]
    page: int
    has_more: bool
