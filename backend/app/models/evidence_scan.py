"""Durable exact-byte antivirus attempts; never permission to view evidence."""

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


class EvidenceScanJob(Base):
    __tablename__ = "evidence_scan_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','retry','blocked','failed','rejected',"
            "'scanned','cancelled')",
            name="valid_status",
        ),
        CheckConstraint(
            "version > 0 AND document_version > 0 AND attempts BETWEEN 0 AND 5",
            name="bounded_versions",
        ),
        CheckConstraint(
            "(status = 'running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) "
            "OR (status <> 'running' AND lease_token IS NULL AND lease_until IS NULL)",
            name="paired_lease",
        ),
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evidence_documents.id", ondelete="RESTRICT"), primary_key=True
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
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EvidenceScanAttempt(Base):
    __tablename__ = "evidence_scan_attempts"
    __table_args__ = (
        UniqueConstraint("document_id", "number", name="uq_evidence_scan_attempt_number"),
        CheckConstraint("number BETWEEN 1 AND 5", name="bounded_number"),
        CheckConstraint(
            "outcome IN ('running','retry','blocked','failed','rejected','scanned',"
            "'cancelled','interrupted')",
            name="valid_outcome",
        ),
        CheckConstraint(
            "(outcome = 'running' AND finished_at IS NULL) OR "
            "(outcome <> 'running' AND finished_at IS NOT NULL AND finished_at >= started_at)",
            name="paired_finish",
        ),
        CheckConstraint(
            "(outcome = 'scanned' AND scanner_version IS NOT NULL AND scanned_digest IS NOT NULL "
            "AND scanned_digest ~ '^[a-f0-9]{64}$' AND error_code IS NULL) OR "
            "(outcome <> 'scanned' AND scanner_version IS NULL AND scanned_digest IS NULL)",
            name="paired_receipt",
        ),
    )
    token: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evidence_scan_jobs.document_id", ondelete="RESTRICT"), index=True
    )
    number: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(16), default="running", server_default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scanner_version: Mapped[str | None] = mapped_column(String(160))
    scanned_digest: Mapped[str | None] = mapped_column(String(64))
    error_code: Mapped[str | None] = mapped_column(String(32))
