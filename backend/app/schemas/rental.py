"""Private rental terms and explicit, bounded integer-kobo charge disclosures."""

import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.auth import EmptyInput

MAX_KOBO = 100_000_000_000_000
STANDARD_CATEGORIES = ("caution_deposit", "service", "agreement", "estate", "utility_deposit")
Category = Literal["caution_deposit", "service", "agreement", "estate", "utility_deposit", "other"]


class ChargeInput(EmptyInput):
    category: Category
    purpose: str = Field(min_length=2, max_length=100)
    amount_kobo: int | None = Field(default=None, ge=0, le=MAX_KOBO, strict=True)
    currency: Literal["NGN"] = "NGN"
    mandatory: bool = Field(strict=True)
    refundability: Literal["non_refundable", "refundable"] | None = None
    refund_conditions: str | None = Field(default=None, max_length=500)
    frequency: Literal["once", "monthly", "yearly"] | None = None
    due_before_move_in_kobo: int | None = Field(default=None, ge=0, le=MAX_KOBO, strict=True)
    receiving_party: str | None = Field(default=None, max_length=100)
    payment_conditions: str | None = Field(default=None, max_length=500)

    @field_validator("purpose", "receiving_party", "refund_conditions", "payment_conditions")
    @classmethod
    def clean_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if any(ord(char) < 32 for char in value):
            raise ValueError("Remove control characters from charge details.")
        return value.strip() or None

    @field_validator("purpose")
    @classmethod
    def valid_purpose(cls, value: str | None) -> str:
        if value is None or len(value) < 2:
            raise ValueError("Name each charge clearly.")
        normalized = re.sub(r"\W+", " ", value.casefold()).strip()
        if normalized in {
            "rent",
            "upfront rent",
            "agency",
            "agency fee",
            "agency charge",
            "agent fee",
            "agent commission",
            "commission",
            "brokerage",
        }:
            raise ValueError("Record rent in rent terms. Agency charges must remain zero.")
        return value

    @model_validator(mode="after")
    def consistent_amounts(self):
        if self.amount_kobo is not None and self.due_before_move_in_kobo is not None:
            if self.due_before_move_in_kobo > self.amount_kobo:
                raise ValueError("The amount due before move-in cannot exceed the charge amount.")
        return self


class RentalTerms(EmptyInput):
    currency: Literal["NGN"] = "NGN"
    rent_amount_kobo: int | None = Field(default=None, ge=1, le=MAX_KOBO, strict=True)
    rent_period: Literal["month", "year"] | None = None
    upfront_periods: int | None = Field(default=None, ge=1, le=24, strict=True)
    available_from: date | None = None
    no_other_mandatory_charges: bool | None = Field(default=None, strict=True)
    charges: list[ChargeInput] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def distinct_charges(self):
        names = [" ".join(charge.purpose.casefold().split()) for charge in self.charges]
        if len(names) != len(set(names)):
            raise ValueError("Each charge purpose must be distinct; record each amount once.")
        if self.no_other_mandatory_charges is True and any(
            charge.category == "other" and charge.mandatory for charge in self.charges
        ):
            raise ValueError("Other mandatory charges contradict the no-other-charges declaration.")
        return self


class RentalSave(RentalTerms):
    expected_version: int = Field(ge=0, strict=True)


class CostBreakdown(EmptyInput):
    currency: Literal["NGN"] = "NGN"
    agency_charge_kobo: Literal[0] = 0
    annual_equivalent_rent_kobo: int | None
    required_upfront_rent_kobo: int | None
    mandatory_non_rent_upfront_kobo: int | None
    required_refundable_deposits_kobo: int | None
    optional_upfront_kobo: int | None
    total_mandatory_move_in_kobo: int | None
    complete: bool
    issues: list[str]


class RentalDetail(RentalTerms):
    id: uuid.UUID
    property_id: uuid.UUID
    state: Literal["draft", "archived"]
    version: int
    created_at: datetime
    updated_at: datetime
    costs: CostBreakdown


class RentalResult(EmptyInput):
    offer: RentalDetail | None
