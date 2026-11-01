"""Structured preliminary observations, explicitly unreviewed."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.auth import EmptyInput

Category = Literal["identity", "letting_authority", "photo_location", "property_visit"]


class FindingMutation(EmptyInput):
    expected_version: int = Field(ge=0, le=256, strict=True)
    expected_assignment_version: int = Field(ge=1, strict=True)
    expected_review_version: int = Field(ge=1, strict=True)
    expected_context: str = Field(pattern="^[0-9a-f]{64}$")


class FindingSave(FindingMutation):
    outcome: Literal["supports_review", "inconsistent", "not_established"]
    reason: Literal[
        "review_observation",
        "evidence_conflict",
        "evidence_missing",
        "unable_to_review",
        "visit_pending",
    ]
    resource_id: uuid.UUID | None = None
    attested: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def source_pair(self):
        if self.outcome == "not_established":
            if (
                self.resource_id is not None
                or self.attested
                or self.reason not in {"evidence_missing", "unable_to_review", "visit_pending"}
            ):
                raise ValueError(
                    "An unestablished check has no supporting source or positive attestation."
                )
        elif (
            not self.resource_id
            or not self.attested
            or self.reason
            != ("review_observation" if self.outcome == "supports_review" else "evidence_conflict")
        ):
            raise ValueError(
                "A reviewed source, explicit attestation and matching reason are required."
            )
        return self


class SourceChoice(EmptyInput):
    id: uuid.UUID
    page: int


class FindingDetail(EmptyInput):
    category: Category
    version: int
    state: str
    effective_state: str
    outcome: str | None
    reason: str | None
    resource_id: uuid.UUID | None
    observed_at: datetime | None
    expires_at: datetime | None
    choices: list[SourceChoice]
    can_save: bool
    can_submit: bool
    can_withdraw: bool
    review_result: Literal["unreviewed"] = "unreviewed"
    check_passed: Literal[False] = False


class FindingChecklist(EmptyInput):
    property_id: uuid.UUID
    assignment_version: int
    review_version: int
    context_digest: str
    server_time: datetime
    deadline: datetime
    items: list[FindingDetail]
    phone_control: Literal["use_existing_phone_verification"] = "use_existing_phone_verification"
    availability: Literal["use_current_owner_declaration"] = "use_current_owner_declaration"
    real_findings_enabled: Literal[False] = False
    publication_eligible: Literal[False] = False
