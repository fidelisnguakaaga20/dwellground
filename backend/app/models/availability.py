"""Private owner declarations, separate from moderation and publication."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

STATES = "state IN ('available', 'pending', 'rented', 'withdrawn')"
DEADLINE = (
    "(state = 'available' AND expires_at IS NOT NULL AND expires_at > declared_at "
    "AND expires_at <= declared_at + interval '30 days') "
    "OR (state <> 'available' AND expires_at IS NULL)"
)


class RentalAvailability(Base):
    __tablename__ = "rental_availability"
    __table_args__ = (
        CheckConstraint(STATES, name="valid_state"),
        CheckConstraint(DEADLINE, name="paired_deadline"),
        CheckConstraint(
            "version > 0 AND property_version > 0 AND offer_version > 0", name="positive_versions"
        ),
    )

    offer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rental_offers.id", ondelete="RESTRICT"), primary_key=True
    )
    state: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    property_version: Mapped[int] = mapped_column(Integer)
    offer_version: Mapped[int] = mapped_column(Integer)
    declared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AvailabilityEvent(Base):
    __tablename__ = "availability_events"
    __table_args__ = (
        UniqueConstraint("offer_id", "version"),
        CheckConstraint(STATES, name="valid_state"),
        CheckConstraint(DEADLINE, name="paired_deadline"),
        CheckConstraint(
            "version > 0 AND property_version > 0 AND offer_version > 0", name="positive_versions"
        ),
        CheckConstraint("action IN ('declared', 'archived')", name="valid_action"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    offer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rental_availability.offer_id", ondelete="RESTRICT"), index=True
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(16))
    state: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    property_version: Mapped[int] = mapped_column(Integer)
    offer_version: Mapped[int] = mapped_column(Integer)
    declared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
