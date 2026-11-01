"""Retained temporary grants and append-only minimal access receipts."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class EvidenceAccessGrant(Base):
    __tablename__ = "evidence_access_grants"
    __table_args__ = (
        CheckConstraint(
            "category IN ('photo_review','identity','letting_authority')", name="category"
        ),
        CheckConstraint(
            "(category='photo_review' AND photo_id IS NOT NULL AND page_id IS NULL) OR "
            "(category IN ('identity','letting_authority') "
            "AND page_id IS NOT NULL AND photo_id IS NULL)",
            name="resource_kind",
        ),
        CheckConstraint("review_version > 0 AND assignment_version > 0", name="versions"),
        CheckConstraint(
            "expires_at > created_at AND expires_at <= created_at + interval '300 seconds'",
            name="bounded_expiry",
        ),
        CheckConstraint("revoked_at IS NULL OR revoked_at >= created_at", name="revocation"),
        CheckConstraint(
            "binding_digest ~ '^[0-9a-f]{64}$' AND grant_digest ~ '^[0-9a-f]{64}$'", name="digests"
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    # Retain the session reference even if an expired session is eventually erased.
    session_id: Mapped[uuid.UUID] = mapped_column()
    property_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("properties.id", ondelete="RESTRICT"))
    category: Mapped[str] = mapped_column(String(20))
    photo_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("property_photos.id", ondelete="RESTRICT")
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evidence_derivative_pages.id", ondelete="RESTRICT")
    )
    review_version: Mapped[int] = mapped_column(Integer)
    assignment_version: Mapped[int] = mapped_column(Integer)
    policy_version: Mapped[int] = mapped_column(
        ForeignKey("evidence_policy_revisions.version", ondelete="RESTRICT")
    )
    binding_digest: Mapped[str] = mapped_column(String(64))
    grant_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvidenceAccessEvent(Base):
    __tablename__ = "evidence_access_events"
    __table_args__ = (
        UniqueConstraint("grant_id", "sequence"),
        CheckConstraint("sequence BETWEEN 1 AND 1000", name="sequence"),
        CheckConstraint("action IN ('issued','read','denied','revoked')", name="action"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    grant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evidence_access_grants.id", ondelete="RESTRICT"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    digest: Mapped[str] = mapped_column(String(64))
