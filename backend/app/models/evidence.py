"""Retained unscanned evidence originals and immutable selection history."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class EvidenceDocument(Base):
    __tablename__ = "evidence_documents"
    __table_args__ = (
        UniqueConstraint("property_id", "request_id", name="uq_evidence_property_request"),
        CheckConstraint("purpose IN ('identity','letting_authority')", name="valid_purpose"),
        CheckConstraint("state IN ('quarantined','removed','withdrawn')", name="valid_state"),
        CheckConstraint("version > 0 AND byte_size BETWEEN 1 AND 10485760", name="bounded_bytes"),
        CheckConstraint(
            "content_digest ~ '^[a-f0-9]{64}$' AND context_digest ~ '^[a-f0-9]{64}$'",
            name="valid_digests",
        ),
        CheckConstraint(
            "(document_format = 'PDF' AND pages IS NOT NULL AND pages BETWEEN 1 AND 20 "
            "AND width IS NULL AND height IS NULL) OR "
            "(document_format IN ('JPEG','PNG','WEBP') AND pages IS NULL AND width IS NOT NULL "
            "AND height IS NOT NULL AND width BETWEEN 1 AND 12000 AND height BETWEEN 1 AND 12000 "
            "AND width::bigint * height::bigint <= 24000000)",
            name="bounded_format",
        ),
        CheckConstraint(
            "(state = 'quarantined' AND withdrawn_at IS NULL) OR "
            "(state IN ('removed','withdrawn') AND withdrawn_at IS NOT NULL)",
            name="paired_withdrawal",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), index=True
    )
    request_id: Mapped[uuid.UUID] = mapped_column()
    purpose: Mapped[str] = mapped_column(String(24))
    policy_version: Mapped[int] = mapped_column(
        ForeignKey("evidence_policy_revisions.version", ondelete="RESTRICT")
    )
    context_digest: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(
        String(16), default="quarantined", server_default="quarantined"
    )
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    byte_size: Mapped[int] = mapped_column(Integer)
    document_format: Mapped[str] = mapped_column(String(4))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    pages: Mapped[int | None] = mapped_column(Integer)
    content_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvidenceEvent(Base):
    __tablename__ = "evidence_events"
    __table_args__ = (
        UniqueConstraint("document_id", "version", name="uq_evidence_event_version"),
        CheckConstraint("version > 0", name="positive_version"),
        CheckConstraint("action IN ('uploaded','removed','withdrawn')", name="valid_action"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evidence_documents.id", ondelete="RESTRICT"), index=True
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
