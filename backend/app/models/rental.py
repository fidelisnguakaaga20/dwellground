"""Private rental offers and separately itemized charges; no publication or payments."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RentalOffer(Base):
    __tablename__ = "rental_offers"
    __table_args__ = (
        Index(
            "uq_rental_offers_current_property",
            "property_id",
            unique=True,
            postgresql_where=text("state <> 'archived'"),
        ),
        CheckConstraint("state IN ('draft', 'archived')", name="valid_state"),
        CheckConstraint("version > 0", name="positive_version"),
        CheckConstraint("currency = 'NGN'", name="valid_currency"),
        CheckConstraint(
            "rent_amount_kobo IS NULL OR rent_amount_kobo BETWEEN 1 AND 100000000000000",
            name="valid_rent",
        ),
        CheckConstraint(
            "rent_period IS NULL OR rent_period IN ('month', 'year')", name="valid_period"
        ),
        CheckConstraint(
            "upfront_periods IS NULL OR upfront_periods BETWEEN 1 AND 24", name="valid_upfront"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), index=True
    )
    state: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    currency: Mapped[str] = mapped_column(String(3), default="NGN", server_default="NGN")
    rent_amount_kobo: Mapped[int | None] = mapped_column(BigInteger)
    rent_period: Mapped[str | None] = mapped_column(String(5))
    upfront_periods: Mapped[int | None] = mapped_column(Integer)
    available_from: Mapped[date | None] = mapped_column(Date)
    no_other_mandatory_charges: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RentalCharge(Base):
    __tablename__ = "rental_charges"
    __table_args__ = (
        UniqueConstraint("offer_id", "position"),
        CheckConstraint("position BETWEEN 0 AND 19", name="valid_position"),
        CheckConstraint("currency = 'NGN'", name="valid_currency"),
        CheckConstraint(
            "category IN ('caution_deposit', 'service', 'agreement', 'estate', "
            "'utility_deposit', 'other')",
            name="valid_category",
        ),
        CheckConstraint(
            "amount_kobo IS NULL OR amount_kobo BETWEEN 0 AND 100000000000000", name="valid_amount"
        ),
        CheckConstraint(
            "due_before_move_in_kobo IS NULL OR "
            "due_before_move_in_kobo BETWEEN 0 AND 100000000000000",
            name="valid_due",
        ),
        CheckConstraint(
            "amount_kobo IS NULL OR due_before_move_in_kobo IS NULL OR "
            "due_before_move_in_kobo <= amount_kobo",
            name="bounded_due",
        ),
        CheckConstraint(
            "refundability IS NULL OR refundability IN ('refundable', 'non_refundable')",
            name="valid_refundability",
        ),
        CheckConstraint(
            "frequency IS NULL OR frequency IN ('once', 'monthly', 'yearly')",
            name="valid_frequency",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    offer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rental_offers.id", ondelete="RESTRICT"))
    position: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(20))
    purpose: Mapped[str] = mapped_column(String(100))
    amount_kobo: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    mandatory: Mapped[bool] = mapped_column(Boolean)
    refundability: Mapped[str | None] = mapped_column(String(16))
    refund_conditions: Mapped[str | None] = mapped_column(String(500))
    frequency: Mapped[str | None] = mapped_column(String(7))
    due_before_move_in_kobo: Mapped[int | None] = mapped_column(BigInteger)
    receiving_party: Mapped[str | None] = mapped_column(String(100))
    payment_conditions: Mapped[str | None] = mapped_column(String(500))


class RentalEvent(Base):
    __tablename__ = "rental_events"
    __table_args__ = (
        UniqueConstraint("offer_id", "version"),
        CheckConstraint("version > 0", name="positive_version"),
        CheckConstraint("action IN ('created', 'updated', 'archived')", name="valid_action"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    offer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rental_offers.id", ondelete="RESTRICT"))
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
