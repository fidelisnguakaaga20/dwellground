"""Private visit-photo consent and retained quarantine; no scan or viewing authority."""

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


class VisitPhotoConsent(Base):
    __tablename__ = "visit_photo_consents"
    __table_args__ = (
        CheckConstraint("version BETWEEN 1 AND 256", name="version"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer)
    digest: Mapped[str] = mapped_column(String(64))


class VisitPhotoConsentEvent(Base):
    __tablename__ = "visit_photo_consent_events"
    __table_args__ = (
        UniqueConstraint("property_id", "version"),
        ForeignKeyConstraint(
            ["property_id", "visit_version"],
            ["field_visit_events.property_id", "field_visit_events.version"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("version BETWEEN 1 AND 256 AND visit_version > 0", name="versions"),
        CheckConstraint("action IN ('permitted','withdrawn','cancelled')", name="action"),
        CheckConstraint(
            "owner_id <> verifier_id AND (action='cancelled' OR actor_id=owner_id)", name="actors"
        ),
        CheckConstraint(
            (
                "(version=1 AND previous_digest IS NULL) OR (version>1 AND previous_digest IS"
                " NOT NULL)"
            ),
            name="link",
        ),
        CheckConstraint(
            (
                "digest ~ '^[0-9a-f]{64}$' AND policy_digest ~ '^[0-9a-f]{64}$' AND "
                "(previous_digest IS NULL OR previous_digest ~ '^[0-9a-f]{64}$')"
            ),
            name="digests",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photo_consents.property_id", ondelete="RESTRICT"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    visit_version: Mapped[int] = mapped_column(Integer)
    policy_version: Mapped[int] = mapped_column(
        ForeignKey("evidence_policy_revisions.version", ondelete="RESTRICT")
    )
    policy_digest: Mapped[str] = mapped_column(String(64))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    verifier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    previous_digest: Mapped[str | None] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))


class VisitPhoto(Base):
    __tablename__ = "visit_photos"
    __table_args__ = (
        UniqueConstraint("property_id", "request_id"),
        ForeignKeyConstraint(
            ["property_id", "consent_version"],
            ["visit_photo_consent_events.property_id", "visit_photo_consent_events.version"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("consent_version > 0 AND version IN (1,2)", name="versions"),
        CheckConstraint("state IN ('quarantined','removed','withdrawn')", name="state"),
        CheckConstraint(
            (
                "(state='quarantined' AND version=1 AND withdrawn_at IS NULL) OR "
                "(state<>'quarantined' AND version=2 AND withdrawn_at IS NOT NULL "
                "AND withdrawn_at >= created_at)"
            ),
            name="withdrawal",
        ),
        CheckConstraint(
            (
                "byte_size BETWEEN 1 AND 10485760 AND width BETWEEN 1 AND 12000 AND height "
                "BETWEEN 1 AND 12000 AND width::bigint * height <= 24000000"
            ),
            name="bounds",
        ),
        CheckConstraint("document_format IN ('JPEG','PNG','WEBP')", name="format"),
        CheckConstraint(
            "content_digest ~ '^[0-9a-f]{64}$' AND source_digest ~ '^[0-9a-f]{64}$'", name="digests"
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), index=True
    )
    request_id: Mapped[uuid.UUID] = mapped_column()
    consent_version: Mapped[int] = mapped_column(Integer)
    source_digest: Mapped[str] = mapped_column(String(64))
    byte_size: Mapped[int] = mapped_column(Integer)
    document_format: Mapped[str] = mapped_column(String(4))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    content_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(12), default="quarantined")
    version: Mapped[int] = mapped_column(Integer, default=1)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VisitPhotoEvent(Base):
    __tablename__ = "visit_photo_events"
    __table_args__ = (
        UniqueConstraint("photo_id", "version"),
        CheckConstraint(
            (
                "version IN (1,2) AND ((version=1 AND action='uploaded' AND previous_digest "
                "IS NULL) OR (version=2 AND action IN ('removed','withdrawn') AND "
                "previous_digest IS NOT NULL))"
            ),
            name="state",
        ),
        CheckConstraint(
            (
                "digest ~ '^[0-9a-f]{64}$' AND (previous_digest IS NULL OR previous_digest ~ "
                "'^[0-9a-f]{64}$')"
            ),
            name="digests",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    photo_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photos.id", ondelete="RESTRICT"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    previous_digest: Mapped[str | None] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))
