"""Reviewed area observations, duties, corrections and retained hash-linked history."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AreaObservation(Base):
    __tablename__ = "area_observations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["node_id", "node_kind"],
            ["geography_nodes.id", "geography_nodes.kind"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("node_kind IN ('neighborhood','locality')", name="selectable_area"),
        CheckConstraint(
            "category IN ('road_access','transport','amenities','water','electricity',"
            "'drainage','commuting')",
            name="category",
        ),
        CheckConstraint(
            "source_type IN ('founder','reporter','landlord','resident','published_source')",
            name="source_type",
        ),
        CheckConstraint(
            "method IN ('site_visit','phone_call','document_review','journey_observation',"
            "'published_source')",
            name="method",
        ),
        CheckConstraint("scope IN ('whole_area','part_of_area','main_road')", name="scope"),
        CheckConstraint("char_length(body) BETWEEN 20 AND 1000", name="bounded_body"),
        CheckConstraint("review_due_on > observed_on", name="review_deadline"),
        CheckConstraint(
            "(state = 'pending' AND version = 1 AND reviewer_id IS NULL AND decided_at IS NULL "
            "AND decision_reason IS NULL) OR "
            "(state = 'withdrawn' AND version = 2 AND reviewer_id IS NULL AND decided_at IS NULL "
            "AND decision_reason IS NULL) OR "
            "(state = 'rejected' AND version = 2 AND reviewer_id IS NOT NULL "
            "AND decided_at IS NOT NULL AND decision_reason IS NOT NULL) OR "
            "(state = 'approved' AND version = 2 AND reviewer_id IS NOT NULL "
            "AND decided_at IS NOT NULL AND decision_reason IS NULL) OR "
            "(state IN ('replaced','retracted') AND version = 3 AND reviewer_id IS NOT NULL "
            "AND decided_at IS NOT NULL AND decision_reason IS NULL)",
            name="state_shape",
        ),
        CheckConstraint(
            "reviewer_id IS NULL OR reviewer_id <> submitter_id", name="independent_review"
        ),
        CheckConstraint("replaces_id IS NULL OR replaces_id <> id", name="distinct_replacement"),
        CheckConstraint(
            "corroborates_id IS NULL OR (corroborates_id <> id "
            "AND state IN ('approved','replaced','retracted'))",
            name="corroboration",
        ),
        # One live correction per record; rejected or withdrawn attempts stay retained.
        Index(
            "uq_area_observations_live_replacement",
            "replaces_id",
            unique=True,
            postgresql_where=text("state IN ('pending','approved')"),
        ),
        Index(
            "uq_area_observations_live_assignment",
            "assignment_id",
            unique=True,
            postgresql_where=text("state IN ('pending','approved')"),
        ),
        Index("ix_area_observations_public", "node_id", "state", "category"),
        Index("ix_area_observations_queue", "state", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    node_id: Mapped[uuid.UUID] = mapped_column()
    node_kind: Mapped[str] = mapped_column(String(24))
    category: Mapped[str] = mapped_column(String(16))
    source_type: Mapped[str] = mapped_column(String(24))
    method: Mapped[str] = mapped_column(String(24))
    scope: Mapped[str] = mapped_column(String(16))
    body: Mapped[str] = mapped_column(Text)
    observed_on: Mapped[date] = mapped_column(Date)
    review_due_on: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)
    replaces_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("area_observations.id", ondelete="RESTRICT")
    )
    corroborates_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("area_observations.id", ondelete="RESTRICT"), index=True
    )
    # Empty only on notes recorded before assignments existed.
    assignment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "area_assignments.id",
            ondelete="RESTRICT",
            use_alter=True,
            name="fk_area_observations_assignment_id_area_assignments",
        )
    )
    submitter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    decision_reason: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AreaObservationEvent(Base):
    __tablename__ = "area_observation_events"
    __table_args__ = (
        UniqueConstraint("observation_id", "sequence"),
        CheckConstraint("sequence BETWEEN 1 AND 3", name="sequence"),
        CheckConstraint(
            "action IN ('submitted','approved','rejected','withdrawn','replaced','retracted')",
            name="action",
        ),
        CheckConstraint("digest ~ '^[a-f0-9]{64}$'", name="digest"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    observation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("area_observations.id", ondelete="RESTRICT"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(12))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reason: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    digest: Mapped[str] = mapped_column(String(64))


class AreaAssignment(Base):
    __tablename__ = "area_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["node_id", "node_kind"],
            ["geography_nodes.id", "geography_nodes.kind"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("node_kind IN ('neighborhood','locality')", name="selectable_area"),
        CheckConstraint(
            "category IN ('road_access','transport','amenities','water','electricity',"
            "'drainage','commuting')",
            name="category",
        ),
        CheckConstraint(
            "(state = 'open' AND version = 1 AND closed_at IS NULL) OR "
            "(state IN ('completed','cancelled') AND version = 2 AND closed_at IS NOT NULL)",
            name="state_shape",
        ),
        CheckConstraint("assignee_id <> assigned_by_id", name="separate_people"),
        Index(
            "uq_area_assignments_open_duty",
            "assignee_id",
            "node_id",
            "category",
            unique=True,
            postgresql_where=text("state = 'open'"),
        ),
        Index(
            "uq_area_assignments_open_replacement",
            "replaces_id",
            unique=True,
            postgresql_where=text("state = 'open'"),
        ),
        Index("ix_area_assignments_queue", "state", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    node_id: Mapped[uuid.UUID] = mapped_column()
    node_kind: Mapped[str] = mapped_column(String(24))
    category: Mapped[str] = mapped_column(String(16))
    assignee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    assigned_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    replaces_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("area_observations.id", ondelete="RESTRICT")
    )
    due_on: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AreaAssignmentEvent(Base):
    __tablename__ = "area_assignment_events"
    __table_args__ = (
        UniqueConstraint("assignment_id", "sequence"),
        CheckConstraint("sequence BETWEEN 1 AND 2", name="sequence"),
        CheckConstraint("action IN ('assigned','completed','cancelled')", name="action"),
        CheckConstraint("digest ~ '^[a-f0-9]{64}$'", name="digest"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("area_assignments.id", ondelete="RESTRICT"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(12))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    digest: Mapped[str] = mapped_column(String(64))


class AreaCorrection(Base):
    __tablename__ = "area_corrections"
    __table_args__ = (
        CheckConstraint(
            "reason IN ('incorrect','outdated','wrong_place','personal_details',"
            "'unsupported_claim')",
            name="reason",
        ),
        CheckConstraint("char_length(body) BETWEEN 20 AND 1000", name="bounded_body"),
        CheckConstraint(
            "(state = 'pending' AND version = 1 AND handled_by_id IS NULL "
            "AND dismissal_reason IS NULL) OR "
            "(state = 'under_review' AND version = 2 AND handled_by_id IS NOT NULL "
            "AND dismissal_reason IS NULL) OR "
            "(state IN ('upheld','superseded') AND version IN (2,3) "
            "AND handled_by_id IS NOT NULL AND dismissal_reason IS NULL) OR "
            "(state = 'dismissed' AND version IN (2,3) AND handled_by_id IS NOT NULL "
            "AND dismissal_reason IS NOT NULL)",
            name="state_shape",
        ),
        CheckConstraint(
            "handled_by_id IS NULL OR handled_by_id <> requester_id", name="independent_handling"
        ),
        Index(
            "uq_area_corrections_live_request",
            "requester_id",
            "observation_id",
            unique=True,
            postgresql_where=text("state IN ('pending','under_review')"),
        ),
        Index("ix_area_corrections_queue", "state", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    observation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("area_observations.id", ondelete="RESTRICT"), index=True
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    reason: Mapped[str] = mapped_column(String(24))
    body: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)
    handled_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    dismissal_reason: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AreaCorrectionEvent(Base):
    __tablename__ = "area_correction_events"
    __table_args__ = (
        UniqueConstraint("correction_id", "sequence"),
        CheckConstraint("sequence BETWEEN 1 AND 3", name="sequence"),
        CheckConstraint(
            "action IN ('submitted','under_review','upheld','dismissed','superseded')",
            name="action",
        ),
        CheckConstraint("digest ~ '^[a-f0-9]{64}$'", name="digest"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    correction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("area_corrections.id", ondelete="RESTRICT"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(12))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reason: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    digest: Mapped[str] = mapped_column(String(64))
