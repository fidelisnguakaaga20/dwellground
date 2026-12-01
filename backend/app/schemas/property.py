"""Strict editable draft fields, private owner responses and address-free summaries."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, SecretStr, field_validator

from app.schemas.auth import Credentials, EmptyInput


class LandlordEnrollment(EmptyInput):
    # Optional (decision 210): when sent, it must match the current password.
    password: SecretStr | None = None
    acknowledgement: bool = Field(strict=True)

    @field_validator("password")
    @classmethod
    def password_bounds(cls, value: SecretStr | None) -> SecretStr | None:
        return None if value is None else Credentials.bounded_password(value)

    @field_validator("acknowledgement")
    @classmethod
    def acknowledge(cls, value: bool) -> bool:
        if not value:
            raise ValueError(
                "Acknowledge that landlord capability does not verify letting authority."
            )
        return value


class DraftFields(EmptyInput):
    label: str = Field(min_length=2, max_length=100)
    property_type: Literal["self_contained", "flat", "house"] | None = None
    bedrooms: int | None = Field(default=None, ge=0, le=50, strict=True)
    bathrooms: int | None = Field(default=None, ge=0, le=50, strict=True)
    furnishing: Literal["unfurnished", "semi_furnished", "furnished"] | None = None
    area_description: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    private_address: str | None = Field(default=None, max_length=500)

    @field_validator("label", "area_description", "description", "private_address")
    @classmethod
    def clean_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if any(ord(character) < 32 and character not in "\n\r\t" for character in value):
            raise ValueError("Remove control characters from the text.")
        return value.strip() or None

    @field_validator("label")
    @classmethod
    def label_required(cls, value: str | None) -> str:
        if value is None or len(value) < 2 or any(ord(character) < 32 for character in value):
            raise ValueError("Enter a draft label of 2–100 characters without control characters.")
        return value


class DraftCreate(DraftFields):
    request_id: uuid.UUID


class DraftUpdate(DraftFields):
    expected_version: int = Field(ge=1, strict=True)


class DraftArchive(EmptyInput):
    expected_version: int = Field(ge=1, strict=True)


class DraftSummary(EmptyInput):
    id: uuid.UUID
    label: str
    state: Literal["draft", "archived"]
    version: int
    updated_at: datetime


class DraftDetail(DraftFields):
    id: uuid.UUID
    state: Literal["draft", "archived"]
    version: int
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class DraftPage(EmptyInput):
    items: list[DraftSummary]
    page: int
    page_size: int
    has_more: bool


class DraftEvent(EmptyInput):
    id: uuid.UUID
    action: Literal["created", "updated", "archived"]
    version: int
    created_at: datetime


class DraftEventPage(EmptyInput):
    items: list[DraftEvent]
    page: int
    page_size: int
    has_more: bool
