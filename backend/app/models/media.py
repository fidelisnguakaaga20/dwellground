"""Durable leased processing; a ready derivative never makes a property public."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class MediaJob(Base):
    __tablename__ = "media_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','retry','blocked','failed',"
            "'rejected','ready','cancelled')",
            name="valid_status",
        ),
        CheckConstraint("version > 0 AND attempts BETWEEN 0 AND 5", name="bounded_attempts"),
        CheckConstraint(
            "derivative_digest IS NULL OR length(derivative_digest) = 64", name="valid_digest"
        ),
        CheckConstraint(
            "(status = 'running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) "
            "OR (status <> 'running' AND lease_token IS NULL AND lease_until IS NULL)",
            name="paired_lease",
        ),
        CheckConstraint(
            "(status IN ('ready','cancelled') AND derivative_key IS NOT NULL "
            "AND derivative_digest IS NOT NULL AND derivative_bytes IS NOT NULL "
            "AND derivative_width IS NOT NULL AND derivative_height IS NOT NULL "
            "AND derivative_bytes BETWEEN 1 AND 2097152 AND derivative_width BETWEEN 1 AND 1600 "
            "AND derivative_height BETWEEN 1 AND 1600 AND scanner_version IS NOT NULL) "
            "OR (status <> 'ready' AND derivative_key IS NULL AND derivative_digest IS NULL "
            "AND derivative_bytes IS NULL AND derivative_width IS NULL "
            "AND derivative_height IS NULL)",
            name="paired_derivative",
        ),
    )

    photo_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("property_photos.id", ondelete="RESTRICT"), primary_key=True
    )
    status: Mapped[str] = mapped_column(
        String(16), default="pending", server_default="pending", index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    lease_token: Mapped[uuid.UUID | None] = mapped_column()
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(32))
    derivative_key: Mapped[uuid.UUID | None] = mapped_column(unique=True)
    derivative_digest: Mapped[str | None] = mapped_column(String(64))
    derivative_bytes: Mapped[int | None] = mapped_column(Integer)
    derivative_width: Mapped[int | None] = mapped_column(Integer)
    derivative_height: Mapped[int | None] = mapped_column(Integer)
    scanner_version: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
