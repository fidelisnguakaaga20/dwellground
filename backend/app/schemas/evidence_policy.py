"""Evidence operating metadata, never document contents or access authority."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.auth import EmptyInput
from app.schemas.pilot import Reference

Category = Literal["identity", "letting_authority", "visit_evidence", "photo_review"]
Reviewer = Literal["administrator", "property_verifier"]
CATEGORIES = {"identity", "letting_authority", "visit_evidence", "photo_review"}
Days = Annotated[int, Field(ge=1, le=3650, strict=True)]


class CategoryRule(EmptyInput):
    category: Category
    raw_retention_days: Days | None = None
    outcome_retention_days: Days | None = None
    reviewer_roles: list[Reviewer] = Field(default_factory=list, max_length=2)
    access_seconds: int | None = Field(default=None, ge=30, le=300, strict=True)

    @model_validator(mode="after")
    def unique_roles(self):
        if len(set(self.reviewer_roles)) != len(self.reviewer_roles):
            raise ValueError("Choose each reviewer role once.")
        self.reviewer_roles.sort()
        return self


class EvidencePolicyValues(EmptyInput):
    state: Literal["draft", "recorded", "withdrawn"]
    processing_reference: Reference | None = None
    verification_reference: Reference | None = None
    access_reference: Reference | None = None
    retention_reference: Reference | None = None
    incident_reference: Reference | None = None
    rules: list[CategoryRule] = Field(default_factory=list, max_length=4)
    underlying_approval_confirmed: bool = Field(default=False, strict=True)
    valid_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None
    withdrawal_reason: (
        Literal["policy_change", "access_concern", "procedure_unavailable"] | None
    ) = None

    @model_validator(mode="after")
    def consistent_contract(self):
        categories = [rule.category for rule in self.rules]
        if len(set(categories)) != len(categories):
            raise ValueError("Record each evidence category once.")
        if (self.valid_from is None) != (self.valid_until is None):
            raise ValueError("Record both decision dates or leave both unknown.")
        if self.valid_from is not None:
            if self.valid_until <= self.valid_from:
                raise ValueError("The deadline must follow the effective date.")
            self.valid_from = self.valid_from.astimezone(UTC)
            self.valid_until = self.valid_until.astimezone(UTC)
        if self.state == "recorded" and not (
            self.processing_reference
            and self.verification_reference
            and self.access_reference
            and self.retention_reference
            and self.incident_reference
            and self.underlying_approval_confirmed
            and self.valid_from
            and set(categories) == CATEGORIES
            and all(
                rule.raw_retention_days is not None
                and rule.outcome_retention_days is not None
                and rule.reviewer_roles
                and rule.access_seconds is not None
                for rule in self.rules
            )
        ):
            raise ValueError("Recorded metadata requires all procedures, category rules and dates.")
        if (self.state == "withdrawn") != (self.withdrawal_reason is not None):
            raise ValueError("Record a reason only when withdrawing policy metadata.")
        self.rules.sort(key=lambda rule: rule.category)
        return self


class EvidencePolicySave(EvidencePolicyValues):
    expected_version: int = Field(ge=0, le=1000, strict=True)


class EvidencePolicyDetail(EmptyInput):
    version: int
    decision: EvidencePolicyValues | None
    effective_state: Literal["unknown", "draft", "recorded", "scheduled", "expired", "withdrawn"]
    server_time: datetime
    recorded_at: datetime | None
    intake_enabled: Literal[False] = False
    staff_file_access_enabled: Literal[False] = False


class EvidencePolicyHistory(EmptyInput):
    items: list[EvidencePolicyDetail]
    page: int
    has_more: bool


class OwnerEvidenceStatus(EmptyInput):
    policy_version: int
    policy_state: Literal["unknown", "draft", "recorded", "scheduled", "expired", "withdrawn"]
    intake_enabled: Literal[False] = False
    staff_file_access_enabled: Literal[False] = False
    publication_eligible: Literal[False] = False
    reason: Literal["evidence_workflow_not_implemented"] = "evidence_workflow_not_implemented"
    server_time: datetime
