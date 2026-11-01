"""Retained operational rejections bound to source and decision review events."""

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


class ReviewRejection(Base):
    __tablename__ = "review_rejections"
    __table_args__ = (
        UniqueConstraint("property_id", "source_version"),
        UniqueConstraint("property_id", "decision_version", name="uq_review_rejections_decision"),
        ForeignKeyConstraint(
            ["property_id", "source_version"],
            ["review_events.property_id", "review_events.version"],
            ondelete="RESTRICT",
            name="fk_review_rejections_source",
        ),
        ForeignKeyConstraint(
            ["property_id", "decision_version"],
            ["review_events.property_id", "review_events.version"],
            ondelete="RESTRICT",
            name="fk_review_rejections_decision",
        ),
        CheckConstraint(
            "source_version > 0 AND decision_version = source_version + 1", name="valid_versions"
        ),
        CheckConstraint(
            "reason IN ('capacity','unsupported_request','duplicate_request')", name="valid_reason"
        ),
        CheckConstraint("context_digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column()
    source_version: Mapped[int] = mapped_column(Integer)
    decision_version: Mapped[int] = mapped_column(Integer)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    context_digest: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
