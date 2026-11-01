"""Reference-only visit scheduling; no findings, evidence or contact disclosure."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, Field

from app.schemas.auth import EmptyInput


class VisitMutation(EmptyInput):
    expected_version: int = Field(ge=0, le=256, strict=True)
    expected_assignment_version: int = Field(ge=1, strict=True)
    expected_review_version: int = Field(ge=1, strict=True)
    expected_context: str = Field(pattern="^[0-9a-f]{64}$")


class VisitProposal(VisitMutation):
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class VisitDecision(VisitMutation):
    action: Literal["consented", "declined", "cancelled"]


class VisitDetail(EmptyInput):
    property_id: uuid.UUID
    version: int
    assignment_version: int
    review_version: int
    context_digest: str
    state: Literal["unplanned", "proposed", "consented", "declined", "cancelled"]
    effective_state: Literal[
        "unplanned", "proposed", "consented", "declined", "cancelled", "stale", "expired"
    ]
    starts_at: datetime | None
    ends_at: datetime | None
    deadline: datetime | None
    server_time: datetime
    can_propose: bool
    can_consent: bool
    can_decline: bool
    can_cancel: bool
    synthetic_mode: bool
    real_visits_enabled: Literal[False] = False
    visit_completed: Literal[False] = False
    publication_eligible: Literal[False] = False
