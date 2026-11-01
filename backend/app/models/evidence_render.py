"""Private raster generations; readiness grants no file access."""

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


class EvidenceRenderJob(Base):
    __tablename__ = "evidence_render_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','retry','failed','ready','cancelled')",
            name="valid_status",
        ),
        CheckConstraint(
            "version > 0 AND document_version > 0 AND attempts BETWEEN 0 AND 3",
            name="bounded_versions",
        ),
        CheckConstraint(
            (
                "(status = 'running' AND lease_token IS NOT NULL AND lease_until IS NOT"
                " NULL) OR (status <> 'running' AND lease_token IS NULL AND lease_until"
                " IS NULL)"
            ),
            name="paired_lease",
        ),
        CheckConstraint(
            (
                "(status = 'ready' AND ready_token IS NOT NULL) OR (status <> 'ready' "
                "AND ready_token IS NULL)"
            ),
            name="paired_ready",
        ),
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evidence_documents.id", ondelete="RESTRICT"), primary_key=True
    )
    source_scan_token: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evidence_scan_attempts.token", ondelete="RESTRICT")
    )
    document_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    lease_token: Mapped[uuid.UUID | None] = mapped_column()
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ready_token: Mapped[uuid.UUID | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EvidenceRenderAttempt(Base):
    __tablename__ = "evidence_render_attempts"
    __table_args__ = (
        UniqueConstraint("document_id", "number", name="uq_evidence_render_attempt_number"),
        CheckConstraint("number BETWEEN 1 AND 3", name="bounded_number"),
        CheckConstraint(
            "outcome IN ('running','retry','failed','ready','cancelled','interrupted')",
            name="valid_outcome",
        ),
        CheckConstraint(
            (
                "(outcome = 'running' AND finished_at IS NULL) OR (outcome <> 'running'"
                " AND finished_at IS NOT NULL AND finished_at >= started_at)"
            ),
            name="paired_finish",
        ),
        CheckConstraint(
            (
                "(outcome = 'ready' AND page_count IS NOT NULL AND page_count BETWEEN 1"
                " AND 20 AND total_bytes IS NOT NULL AND total_bytes BETWEEN 1 AND "
                "8388608 AND renderer IS NOT NULL AND error_code IS NULL) OR (outcome "
                "<> 'ready' AND page_count IS NULL AND total_bytes IS NULL AND renderer"
                " IS NULL)"
            ),
            name="paired_result",
        ),
    )
    token: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evidence_render_jobs.document_id", ondelete="RESTRICT"), index=True
    )
    number: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(16), default="running", server_default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    page_count: Mapped[int | None] = mapped_column(Integer)
    total_bytes: Mapped[int | None] = mapped_column(Integer)
    renderer: Mapped[str | None] = mapped_column(String(80))
    error_code: Mapped[str | None] = mapped_column(String(32))


class EvidenceDerivativePage(Base):
    __tablename__ = "evidence_derivative_pages"
    __table_args__ = (
        UniqueConstraint("generation_token", "ordinal", name="uq_evidence_derivative_ordinal"),
        CheckConstraint(
            "ordinal BETWEEN 1 AND 20 AND byte_size BETWEEN 1 AND 2097152", name="bounded_page"
        ),
        CheckConstraint(
            "width BETWEEN 1 AND 1600 AND height BETWEEN 1 AND 1600", name="bounded_dimensions"
        ),
        CheckConstraint("content_digest ~ '^[a-f0-9]{64}$'", name="valid_digest"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    generation_token: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evidence_render_attempts.token", ondelete="RESTRICT"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    byte_size: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    content_digest: Mapped[str] = mapped_column(String(64))
