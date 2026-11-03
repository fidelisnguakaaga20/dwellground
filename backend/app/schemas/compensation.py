"""Verifier compensation metadata; no payment instrument or money movement."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.auth import EmptyInput

WithholdReason = Literal[
    "duplicate_submission", "fabricated_evidence", "incomplete_work", "duty_cancelled"
]
State = Literal["not_agreed", "agreed", "acknowledged", "approved", "withheld", "paid"]


class CompensationAction(EmptyInput):
    expected_version: int = Field(ge=0, le=4, strict=True)
    action: Literal["agree", "acknowledge", "approve", "withhold", "pay"]
    amount_naira: int | None = Field(default=None, ge=1, le=1_000_000, strict=True)
    withhold_reason: WithholdReason | None = None
    payment_reference: str | None = Field(default=None, pattern="^[A-Za-z0-9-]{6,40}$")

    @model_validator(mode="after")
    def matching_fields(self):
        if (
            (self.action == "agree") != (self.amount_naira is not None)
            or (self.action == "withhold") != (self.withhold_reason is not None)
            or (self.action == "pay") != (self.payment_reference is not None)
        ):
            raise ValueError(
                "Agreement needs an amount, withholding a reason and payment a reference; "
                "other actions take none."
            )
        return self


class CompensationItem(EmptyInput):
    assignment_version: int
    version: int
    state: State
    duty_current: bool
    amount_kobo: int | None
    currency: Literal["NGN"] = "NGN"
    withhold_reason: WithholdReason | None
    payment_reference: str | None
    reviewed_checks: int
    updated_at: datetime | None
    can_agree: bool
    can_acknowledge: bool
    can_approve: bool
    can_withhold: bool
    can_pay: bool


class CompensationView(EmptyInput):
    property_id: uuid.UUID
    role: Literal["administrator", "verifier"]
    server_time: datetime
    items: list[CompensationItem]
    real_payments_enabled: Literal[False] = False
    publication_eligible: Literal[False] = False
