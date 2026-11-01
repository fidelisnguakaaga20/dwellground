"""Metadata-only responses, never file paths, names, EXIF or download URLs."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt


class PhotoProcessing(BaseModel):
    status: Literal[
        "pending", "running", "retry", "blocked", "failed", "rejected", "ready", "cancelled"
    ]
    version: int
    attempts: int
    message: str
    preview_available: bool
    retry_available: bool
    width: int | None = None
    height: int | None = None


class PhotoDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    state: Literal["quarantined", "removed", "withdrawn"]
    version: int
    byte_size: int
    width: int
    height: int
    image_format: Literal["JPEG", "PNG", "WEBP"]
    created_at: datetime
    withdrawn_at: datetime | None
    processing: PhotoProcessing | None = None


class PhotoList(BaseModel):
    items: list[PhotoDetail]
    current_count: int
    limit: Literal[12] = 12
    scanner_configured: bool


class PhotoRemove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[StrictInt, Field(ge=1)]
