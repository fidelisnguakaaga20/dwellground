"""Private preliminary review requests, never publication decisions."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ListingReview(Base):
    __tablename__ = "listing_reviews"
    __table_args__ = (
        CheckConstraint(
            "state IN ('draft', 'submitted', 'rejected', 'archived')", name="valid_state"
        ),
        CheckConstraint(
            "version > 0 AND property_version > 0 AND offer_version > 0 "
            "AND availability_version > 0",
            name="positive_versions",
        ),
        CheckConstraint("context_digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
    )

    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), primary_key=True
    )
    offer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rental_offers.id", ondelete="RESTRICT"), unique=True
    )
    state: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    property_version: Mapped[int] = mapped_column(Integer)
    offer_version: Mapped[int] = mapped_column(Integer)
    availability_version: Mapped[int] = mapped_column(Integer)
    context_digest: Mapped[str] = mapped_column(String(64))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReviewEvent(Base):
    __tablename__ = "review_events"
    __table_args__ = (
        UniqueConstraint("property_id", "version"),
        CheckConstraint("version > 0", name="positive_version"),
        CheckConstraint(
            "action IN ('submitted', 'withdrawn', 'rejected', 'archived')", name="valid_action"
        ),
        CheckConstraint("context_digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("listing_reviews.property_id", ondelete="RESTRICT"), index=True
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    context_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
