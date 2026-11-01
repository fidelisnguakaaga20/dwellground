"""Retained private visit-photo generations; readiness grants no file access."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class VisitPhotoRenderJob(Base):
    __tablename__ = "visit_photo_render_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','retry','failed','ready','cancelled')", name="status"
        ),
        CheckConstraint(
            "photo_version > 0 AND version > 0 AND attempts BETWEEN 0 AND 3", name="versions"
        ),
        CheckConstraint("source_digest ~ '^[a-f0-9]{64}$'", name="source"),
        CheckConstraint(
            "(status='running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) OR "
            "(status<>'running' AND lease_token IS NULL AND lease_until IS NULL)",
            name="lease",
        ),
        CheckConstraint(
            "(status='ready' AND ready_token IS NOT NULL) OR "
            "(status<>'ready' AND ready_token IS NULL)",
            name="ready",
        ),
    )
    photo_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photos.id", ondelete="RESTRICT"), primary_key=True
    )
    source_scan_token: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photo_scan_attempts.token", ondelete="RESTRICT")
    )
    photo_version: Mapped[int] = mapped_column(Integer)
    source_digest: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[uuid.UUID | None] = mapped_column()
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ready_token: Mapped[uuid.UUID | None] = mapped_column()


class VisitPhotoRenderAttempt(Base):
    __tablename__ = "visit_photo_render_attempts"
    __table_args__ = (
        UniqueConstraint("photo_id", "number"),
        CheckConstraint("number BETWEEN 1 AND 3 AND photo_version > 0", name="versions"),
        CheckConstraint("source_digest ~ '^[a-f0-9]{64}$'", name="source"),
        CheckConstraint(
            "outcome IN ('running','retry','failed','ready','cancelled','interrupted')",
            name="outcome",
        ),
        CheckConstraint(
            "(outcome='running' AND finished_at IS NULL AND receipt_digest IS NULL) OR "
            "(outcome<>'running' AND finished_at IS NOT NULL AND finished_at >= started_at "
            "AND receipt_digest IS NOT NULL AND receipt_digest ~ '^[a-f0-9]{64}$')",
            name="finish",
        ),
        CheckConstraint(
            "(outcome='ready' AND renderer IS NOT NULL AND total_bytes BETWEEN 1 AND 2097152 "
            "AND total_bytes IS NOT NULL AND authorized_until IS NOT NULL "
            "AND finished_at < authorized_until AND error_code IS NULL) OR "
            "(outcome<>'ready' AND renderer IS NULL AND total_bytes IS NULL "
            "AND authorized_until IS NULL)",
            name="result",
        ),
    )
    token: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    photo_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photo_render_jobs.photo_id", ondelete="RESTRICT"), index=True
    )
    source_scan_token: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photo_scan_attempts.token", ondelete="RESTRICT")
    )
    photo_version: Mapped[int] = mapped_column(Integer)
    source_digest: Mapped[str] = mapped_column(String(64))
    number: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    renderer: Mapped[str | None] = mapped_column(String(80))
    total_bytes: Mapped[int | None] = mapped_column(Integer)
    authorized_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(32))
    receipt_digest: Mapped[str | None] = mapped_column(String(64))


class VisitPhotoDerivative(Base):
    __tablename__ = "visit_photo_derivatives"
    __table_args__ = (
        UniqueConstraint("generation_token"),
        CheckConstraint("ordinal = 1 AND byte_size BETWEEN 1 AND 2097152", name="bounds"),
        CheckConstraint(
            "width BETWEEN 1 AND 1600 AND height BETWEEN 1 AND 1600", name="dimensions"
        ),
        CheckConstraint("content_digest ~ '^[a-f0-9]{64}$'", name="digest"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    generation_token: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photo_render_attempts.token", ondelete="RESTRICT"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    byte_size: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    content_digest: Mapped[str] = mapped_column(String(64))
