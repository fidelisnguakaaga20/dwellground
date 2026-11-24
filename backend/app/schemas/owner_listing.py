"""Owner-published listings (SRS-A-003, decision 204)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput
from app.schemas.review import ReviewCheck

Reason = Literal[
    "not_listed",
    "removed",
    "owner",
    "account",
    "phone",
    "property_details",
    "area",
    "coverage",
    "costs",
    "amenities",
    "photos",
    "availability",
    "reports",
]


class OwnerListingStatus(EmptyInput):
    property_id: uuid.UUID
    version: int
    state: Literal["not_listed", "listed", "unlisted", "removed"]
    published: bool
    reasons: list[Reason]
    checks: list[ReviewCheck]
    can_publish: bool
    can_unpublish: bool
    declaration: str
    listed_at: datetime | None
    removed_reason: Literal["report_under_review", "evidence_concern", "policy_breach"] | None
    server_time: datetime


class OwnerListingPublish(EmptyInput):
    expected_version: int = Field(ge=0, le=1000)
    confirmed: bool


class OwnerListingUnpublish(EmptyInput):
    expected_version: int = Field(ge=1, le=1000)
