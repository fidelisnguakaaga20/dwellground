"""Separate session-bound visit-photo grants and retained access history."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class VisitPhotoAccessGrant(Base):
    __tablename__ = "visit_photo_access_grants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["property_id", "visit_version"],
            ["field_visit_events.property_id", "field_visit_events.version"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["property_id", "consent_version"],
            ["visit_photo_consent_events.property_id", "visit_photo_consent_events.version"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "review_version > 0 AND assignment_version > 0 AND visit_version > 0 "
            "AND consent_version > 0",
            name="versions",
        ),
        CheckConstraint(
            "expires_at > created_at AND expires_at <= created_at + interval '300 seconds' "
            "AND expires_at <= authorized_until",
            name="expiry",
        ),
        CheckConstraint("revoked_at IS NULL OR revoked_at >= created_at", name="revocation"),
        CheckConstraint(
            "binding_digest ~ '^[a-f0-9]{64}$' AND grant_digest ~ '^[a-f0-9]{64}$'", name="digests"
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    session_id: Mapped[uuid.UUID] = mapped_column()
    property_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("properties.id", ondelete="RESTRICT"))
    photo_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photos.id", ondelete="RESTRICT"), index=True
    )
    page_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photo_derivatives.id", ondelete="RESTRICT")
    )
    review_version: Mapped[int] = mapped_column(Integer)
    assignment_version: Mapped[int] = mapped_column(Integer)
    visit_version: Mapped[int] = mapped_column(Integer)
    consent_version: Mapped[int] = mapped_column(Integer)
    policy_version: Mapped[int] = mapped_column(
        ForeignKey("evidence_policy_revisions.version", ondelete="RESTRICT")
    )
    binding_digest: Mapped[str] = mapped_column(String(64))
    grant_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    authorized_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VisitPhotoAccessEvent(Base):
    __tablename__ = "visit_photo_access_events"
    __table_args__ = (
        UniqueConstraint("grant_id", "sequence"),
        CheckConstraint("sequence BETWEEN 1 AND 1000", name="sequence"),
        CheckConstraint("action IN ('issued','read','denied','revoked')", name="action"),
        CheckConstraint("digest ~ '^[a-f0-9]{64}$'", name="digest"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    grant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photo_access_grants.id", ondelete="RESTRICT"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    digest: Mapped[str] = mapped_column(String(64))
