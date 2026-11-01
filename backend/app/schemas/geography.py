"""Provisional location contracts; unknown is not approved coverage."""

import unicodedata
import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.auth import EmptyInput

Kind = Literal["country", "region", "administrative_unit", "neighborhood", "locality"]


class NodeCreate(EmptyInput):
    request_id: uuid.UUID
    parent_id: uuid.UUID | None
    kind: Kind
    label: str = Field(min_length=2, max_length=80, strict=True)

    @field_validator("label")
    @classmethod
    def clean_label(cls, value: str) -> str:
        if any(unicodedata.category(char).startswith("C") or char in "<>" for char in value):
            raise ValueError("Use a plain place label without control characters or markup.")
        value = " ".join(unicodedata.normalize("NFC", value).split())
        if not 2 <= len(value) <= 80 or len(value.casefold()) > 160:
            raise ValueError("Enter a place label within the supported length.")
        return value


class NodeDetail(EmptyInput):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    kind: Kind
    label: str
    pilot_approved: Literal[False] = False


class NodePage(EmptyInput):
    items: list[NodeDetail]
    path: list[NodeDetail]
    page: int
    has_more: bool
    can_manage: bool


class LocationSave(EmptyInput):
    node_id: uuid.UUID | None
    expected_version: int = Field(ge=0, strict=True)
    expected_property_version: int = Field(ge=1, strict=True)


class LocationDetail(EmptyInput):
    property_id: uuid.UUID
    node_id: uuid.UUID | None
    path: list[NodeDetail]
    version: int
    property_version: int
    updated_at: datetime | None
    can_update: bool
    pilot_approved: Literal[False] = False
