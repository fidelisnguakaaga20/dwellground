"""Exact-version publication decisions; eligibility is always recomputed on reads."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ListingPublication(Base):
    __tablename__ = "listing_publications"
    __table_args__ = (
        CheckConstraint("version BETWEEN 1 AND 1000", name="versions"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer)
    digest: Mapped[str] = mapped_column(String(64))


class ListingPublicationEvent(Base):
    __tablename__ = "listing_publication_events"
    __table_args__ = (
        UniqueConstraint("property_id", "version"),
        CheckConstraint(
            "version BETWEEN 1 AND 1000 AND review_version > 0 AND property_version > 0 AND "
            "offer_version > 0 AND assignment_version > 1 AND identity_version > 0 AND "
            "authority_version > 0 AND photo_version > 0 AND visit_version > 0",
            name="versions",
        ),
        CheckConstraint(
            "(action = 'approved' AND suspend_reason IS NULL) OR (action = 'suspended' AND "
            "suspend_reason IN ('report_under_review','evidence_concern','policy_breach'))",
            name="action",
        ),
        CheckConstraint("actor_id <> owner_id", name="actors"),
        CheckConstraint(
            "(version = 1 AND previous_digest IS NULL) OR (version > 1 AND previous_digest ~ "
            "'^[0-9a-f]{64}$')",
            name="history_link",
        ),
        CheckConstraint(
            "digest ~ '^[0-9a-f]{64}$' AND context_digest ~ '^[0-9a-f]{64}$' AND "
            "photo_digest ~ '^[0-9a-f]{64}$'",
            name="digests",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("listing_publications.property_id", ondelete="RESTRICT"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(12))
    suspend_reason: Mapped[str | None] = mapped_column(String(24))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    review_version: Mapped[int] = mapped_column(Integer)
    context_digest: Mapped[str] = mapped_column(String(64))
    property_version: Mapped[int] = mapped_column(Integer)
    offer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rental_offers.id", ondelete="RESTRICT"))
    offer_version: Mapped[int] = mapped_column(Integer)
    assignment_version: Mapped[int] = mapped_column(Integer)
    identity_version: Mapped[int] = mapped_column(Integer)
    authority_version: Mapped[int] = mapped_column(Integer)
    photo_version: Mapped[int] = mapped_column(Integer)
    visit_version: Mapped[int] = mapped_column(Integer)
    photo_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    previous_digest: Mapped[str | None] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))
