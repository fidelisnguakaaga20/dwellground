"""Immutable correction requests; each binds an existing submitted review event."""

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


class ReviewChangeRequest(Base):
    __tablename__ = "review_change_requests"
    __table_args__ = (
        UniqueConstraint("property_id", "review_version"),
        ForeignKeyConstraint(
            ["property_id", "review_version"],
            ["review_events.property_id", "review_events.version"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("review_version > 0", name="positive_review_version"),
        CheckConstraint("reason_mask BETWEEN 1 AND 63", name="valid_reasons"),
        CheckConstraint("context_digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column()
    review_version: Mapped[int] = mapped_column(Integer)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    context_digest: Mapped[str] = mapped_column(String(64))
    reason_mask: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
