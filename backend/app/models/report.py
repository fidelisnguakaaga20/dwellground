"""Private user reports, rental outcomes and viewing feedback (SRS 21)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

SUBJECTS = ("listing", "enquiry", "viewing")
REASONS = (
    "false_availability",
    "impersonation",
    "hidden_charges",
    "misleading_photos",
    "wrong_address",
    "suspicious_payment",
    "abusive_conduct",
    "unsafe_viewing",
)
REPORT_STATES = ("open", "reviewing", "resolved", "withdrawn")
RESOLUTIONS = ("action_taken", "no_breach_found", "not_enough_information")
REPORT_ACTIONS = ("filed", "withdrawn", "claimed", "suspended_listing", "resolved")
OUTCOME_ACTIONS = (
    "tenant_reported",
    "tenant_retracted",
    "owner_reported",
    "owner_retracted",
    "reviewed_confirmed",
    "reviewed_not_confirmed",
)


class UserReport(Base):
    __tablename__ = "user_reports"
    __table_args__ = (
        UniqueConstraint("reporter_id", "request_id"),
        CheckConstraint("reporter_id <> reported_id", name="participants"),
        CheckConstraint("subject IN " + str(SUBJECTS), name="subject"),
        CheckConstraint("reason IN " + str(REASONS), name="reason"),
        CheckConstraint("state IN " + str(REPORT_STATES), name="state"),
        CheckConstraint("char_length(note) <= 1000", name="note"),
        # Only reviewing cases have an assigned administrator; only resolved ones a resolution.
        CheckConstraint(
            "(state = 'open' AND assigned_id IS NULL AND resolution IS NULL) OR "
            "(state = 'withdrawn' AND resolution IS NULL) OR "
            "(state = 'reviewing' AND assigned_id IS NOT NULL AND resolution IS NULL) OR "
            "(state = 'resolved' AND assigned_id IS NOT NULL AND resolution IN "
            + str(RESOLUTIONS)
            + ")",
            name="resolution",
        ),
        CheckConstraint("version BETWEEN 1 AND 100", name="version"),
        # One open or reviewing report per reporter and subject; closed ones are kept.
        Index(
            "ix_user_reports_one_active",
            "reporter_id",
            "subject",
            "subject_id",
            unique=True,
            postgresql_where=text("state IN ('open','reviewing')"),
        ),
        Index("ix_user_reports_reporter_time", "reporter_id", "created_at"),
        Index("ix_user_reports_state_time", "state", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    reporter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    request_id: Mapped[uuid.UUID]
    subject: Mapped[str] = mapped_column(String(7))
    subject_id: Mapped[uuid.UUID]
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), index=True
    )
    reported_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    reason: Mapped[str] = mapped_column(String(18))
    note: Mapped[str] = mapped_column(String(1000))
    state: Mapped[str] = mapped_column(String(9))
    assigned_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    resolution: Mapped[str | None] = mapped_column(String(22))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UserReportEvent(Base):
    __tablename__ = "user_report_events"
    __table_args__ = (
        UniqueConstraint("report_id", "sequence", name="uq_user_report_events_sequence"),
        CheckConstraint("sequence BETWEEN 1 AND 100", name="sequence"),
        CheckConstraint("action IN " + str(REPORT_ACTIONS), name="action"),
        CheckConstraint("char_length(staff_note) <= 500", name="staff_note"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_reports.id", ondelete="RESTRICT"))
    sequence: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(17))
    detail: Mapped[str | None] = mapped_column(String(22))
    staff_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RentalOutcome(Base):
    __tablename__ = "rental_outcomes"
    __table_args__ = (
        UniqueConstraint("property_id", "tenant_id"),
        CheckConstraint("tenant_id <> owner_id", name="participants"),
        CheckConstraint(
            "(review IS NULL AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
            "(review IN ('confirmed','not_confirmed') AND reviewed_by IS NOT NULL "
            "AND reviewed_at IS NOT NULL)",
            name="review",
        ),
        CheckConstraint("version BETWEEN 1 AND 100", name="version"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("properties.id", ondelete="RESTRICT"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    tenant_reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner_reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review: Mapped[str | None] = mapped_column(String(13))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RentalOutcomeEvent(Base):
    __tablename__ = "rental_outcome_events"
    __table_args__ = (
        UniqueConstraint("outcome_id", "sequence", name="uq_rental_outcome_events_sequence"),
        CheckConstraint("sequence BETWEEN 1 AND 100", name="sequence"),
        CheckConstraint("action IN " + str(OUTCOME_ACTIONS), name="action"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    outcome_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rental_outcomes.id", ondelete="RESTRICT")
    )
    sequence: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(22))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ViewingFeedback(Base):
    __tablename__ = "viewing_feedback"
    __table_args__ = (
        UniqueConstraint("viewing_id", "author", name="uq_viewing_feedback_author"),
        CheckConstraint("author IN ('tenant','owner')", name="author"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating"),
        CheckConstraint("char_length(comment) <= 500", name="comment"),
        Index("ix_viewing_feedback_time", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    viewing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("viewings.id", ondelete="RESTRICT"))
    author: Mapped[str] = mapped_column(String(6))
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
