"""Safe owner metadata; no file contents, storage keys or internal policy references."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.auth import EmptyInput

Purpose = Literal["identity", "letting_authority"]


class EvidenceDetail(EmptyInput):
    id: uuid.UUID
    purpose: Purpose
    state: Literal["quarantined", "removed", "withdrawn"]
    version: int
    byte_size: int
    document_format: Literal["PDF", "JPEG", "PNG", "WEBP"]
    created_at: datetime
    binding_current: bool
    scan_state: Literal[
        "not_scanned",
        "pending",
        "running",
        "retry",
        "blocked",
        "failed",
        "rejected",
        "scanned",
        "cancelled",
        "stale",
    ] = "not_scanned"
    preview_available: Literal[False] = False
    derivative_state: Literal[
        "unavailable", "pending", "running", "retry", "failed", "ready", "cancelled", "stale"
    ] = "unavailable"
    derivative_pages: int | None = Field(default=None, ge=1, le=20)
    staff_file_access_enabled: Literal[False] = False


class EvidenceList(EmptyInput):
    items: list[EvidenceDetail]
    synthetic_intake_available: bool
    intake_enabled: Literal[False] = False
    staff_file_access_enabled: Literal[False] = False


class EvidenceRemove(EmptyInput):
    expected_version: int = Field(ge=1, le=1000000, strict=True)
