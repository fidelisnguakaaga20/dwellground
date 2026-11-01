"""Metadata-only private visit-photo contracts."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput


class ConsentDecision(EmptyInput):
    expected_version: int = Field(ge=0, le=256, strict=True)
    expected_visit_version: int = Field(ge=0, le=256, strict=True)
    expected_policy_version: int = Field(ge=0, strict=True)
    action: Literal["permitted", "withdrawn"]
    acknowledgement: bool = Field(default=False, strict=True)


class PhotoDetail(EmptyInput):
    id: uuid.UUID
    version: int
    consent_version: int
    state: str
    byte_size: int
    document_format: str
    created_at: datetime
    source_current: bool
    can_remove: bool
    scan_state: Literal[
        "pending",
        "running",
        "retry",
        "blocked",
        "failed",
        "rejected",
        "scanned",
        "cancelled",
        "stale",
    ]
    file_access_enabled: Literal[False] = False
    preparation_state: Literal[
        "awaiting_scan", "pending", "running", "retry", "failed", "ready", "cancelled", "stale"
    ]


class PhotoRemove(EmptyInput):
    expected_version: int = Field(ge=1, le=2, strict=True)


class CollectionDetail(EmptyInput):
    property_id: uuid.UUID
    version: int
    visit_version: int
    policy_version: int
    state: str
    effective_state: str
    starts_at: datetime | None
    ends_at: datetime | None
    server_time: datetime
    deadline: datetime | None
    can_permit: bool
    can_withdraw: bool
    can_upload: bool
    synthetic_mode: bool
    items: list[PhotoDetail]
    file_access_enabled: Literal[False] = False
    visit_completed: Literal[False] = False
    publication_eligible: Literal[False] = False
