"""Retained exact-source scan attempts for independent visit photographs."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class VisitPhotoScanJob(Base):
    __tablename__ = "visit_photo_scan_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','retry','blocked','failed','rejected',"
            "'scanned','cancelled')",
            name="status",
        ),
        CheckConstraint(
            "photo_version > 0 AND version > 0 AND attempts BETWEEN 0 AND 5", name="versions"
        ),
        CheckConstraint("source_digest ~ '^[a-f0-9]{64}$'", name="source"),
        CheckConstraint(
            "(status='running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) OR "
            "(status<>'running' AND lease_token IS NULL AND lease_until IS NULL)",
            name="lease",
        ),
    )
    photo_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photos.id", ondelete="RESTRICT"), primary_key=True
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


class VisitPhotoScanAttempt(Base):
    __tablename__ = "visit_photo_scan_attempts"
    __table_args__ = (
        UniqueConstraint("photo_id", "number"),
        CheckConstraint("number BETWEEN 1 AND 5 AND photo_version > 0", name="versions"),
        CheckConstraint("source_digest ~ '^[a-f0-9]{64}$'", name="source"),
        CheckConstraint(
            "outcome IN ('running','retry','blocked','failed','rejected','scanned',"
            "'cancelled','interrupted')",
            name="outcome",
        ),
        CheckConstraint(
            "(outcome='running' AND finished_at IS NULL AND receipt_digest IS NULL) OR "
            "(outcome<>'running' AND finished_at IS NOT NULL AND finished_at >= started_at "
            "AND receipt_digest IS NOT NULL AND receipt_digest ~ '^[a-f0-9]{64}$')",
            name="finish",
        ),
        CheckConstraint(
            "(outcome='scanned' AND scanner_version IS NOT NULL AND scanned_digest IS NOT NULL "
            "AND scanned_digest ~ '^[a-f0-9]{64}$' AND error_code IS NULL "
            "AND authorized_until IS NOT NULL AND finished_at < authorized_until) OR "
            "(outcome<>'scanned' AND scanner_version IS NULL AND scanned_digest IS NULL "
            "AND authorized_until IS NULL)",
            name="receipt",
        ),
    )
    token: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    photo_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visit_photo_scan_jobs.photo_id", ondelete="RESTRICT"), index=True
    )
    photo_version: Mapped[int] = mapped_column(Integer)
    source_digest: Mapped[str] = mapped_column(String(64))
    number: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scanner_version: Mapped[str | None] = mapped_column(String(160))
    scanned_digest: Mapped[str | None] = mapped_column(String(64))
    error_code: Mapped[str | None] = mapped_column(String(32))
    authorized_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    receipt_digest: Mapped[str | None] = mapped_column(String(64))
