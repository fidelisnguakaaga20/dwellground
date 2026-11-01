"""Preliminary staff duties, never verification outcomes."""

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


class VerificationAssignment(Base):
    __tablename__ = "verification_assignments"
    __table_args__ = (
        CheckConstraint("version > 0 AND review_version > 0", name="positive_versions"),
        CheckConstraint("context_digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
        CheckConstraint(
            "state IN ('assigned','accepted','declined','cancelled')", name="valid_state"
        ),
        CheckConstraint("assigned_by_user_id <> assignee_user_id", name="separate_assignee"),
        ForeignKeyConstraint(
            ["property_id", "review_version"],
            ["review_events.property_id", "review_events.version"],
            ondelete="RESTRICT",
        ),
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("listing_reviews.property_id", ondelete="RESTRICT"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer)
    review_version: Mapped[int] = mapped_column(Integer)
    context_digest: Mapped[str] = mapped_column(String(64))
    assignee_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    assigned_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    state: Mapped[str] = mapped_column(String(16))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VerificationAssignmentEvent(Base):
    __tablename__ = "verification_assignment_events"
    __table_args__ = (
        UniqueConstraint("property_id", "version"),
        CheckConstraint("version > 0 AND review_version > 0", name="positive_versions"),
        CheckConstraint("context_digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
        CheckConstraint(
            "(action IN ('assigned','accepted') AND reason IS NULL) OR "
            "(action = 'declined' AND reason IS NOT NULL "
            "AND reason IN ('capacity','conflict','scheduling')) OR "
            "(action = 'cancelled' AND reason IS NOT NULL "
            "AND reason IN "
            "('administrator','review_withdrawn','review_rejected','property_archived'))",
            name="valid_action_reason",
        ),
        CheckConstraint(
            "(action IN ('accepted','declined') AND actor_user_id=assignee_user_id) OR "
            "(action IN ('assigned','cancelled') AND actor_user_id<>assignee_user_id)",
            name="actor_relationship",
        ),
        ForeignKeyConstraint(
            ["property_id", "review_version"],
            ["review_events.property_id", "review_events.version"],
            ondelete="RESTRICT",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("verification_assignments.property_id", ondelete="RESTRICT"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    review_version: Mapped[int] = mapped_column(Integer)
    context_digest: Mapped[str] = mapped_column(String(64))
    assignee_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(24))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
