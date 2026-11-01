"""Retained appointment proposals and owner decisions, never completed checks."""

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


class FieldVisitSchedule(Base):
    __tablename__ = "field_visit_schedules"
    __table_args__ = (
        CheckConstraint("version BETWEEN 1 AND 256", name="bounded_version"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer)
    digest: Mapped[str] = mapped_column(String(64))


class FieldVisitEvent(Base):
    __tablename__ = "field_visit_events"
    __table_args__ = (
        UniqueConstraint("property_id", "version"),
        CheckConstraint("version BETWEEN 1 AND 256", name="bounded_version"),
        CheckConstraint("assignment_version > 0 AND review_version > 0", name="source_versions"),
        CheckConstraint(
            "digest ~ '^[0-9a-f]{64}$' AND context_digest ~ '^[0-9a-f]{64}$' "
            "AND (previous_digest IS NULL OR previous_digest ~ '^[0-9a-f]{64}$')",
            name="valid_digests",
        ),
        CheckConstraint(
            "(version=1 AND previous_digest IS NULL) OR "
            "(version>1 AND previous_digest IS NOT NULL)",
            name="linked_history",
        ),
        CheckConstraint(
            "action IN ('proposed','consented','declined','cancelled')", name="valid_action"
        ),
        CheckConstraint(
            "ends_at > starts_at AND ends_at <= starts_at + interval '2 hours'",
            name="bounded_window",
        ),
        CheckConstraint("owner_id <> verifier_id", name="separate_participants"),
        CheckConstraint(
            "(action='proposed' AND actor_id=verifier_id) OR "
            "(action IN ('consented','declined') AND actor_id=owner_id) OR action='cancelled'",
            name="decision_actor",
        ),
        ForeignKeyConstraint(
            ["property_id", "assignment_version"],
            [
                "verification_assignment_events.property_id",
                "verification_assignment_events.version",
            ],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["property_id", "review_version"],
            ["review_events.property_id", "review_events.version"],
            ondelete="RESTRICT",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("field_visit_schedules.property_id", ondelete="RESTRICT"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    assignment_version: Mapped[int] = mapped_column(Integer)
    review_version: Mapped[int] = mapped_column(Integer)
    context_digest: Mapped[str] = mapped_column(String(64))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    verifier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(16))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    previous_digest: Mapped[str | None] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))
