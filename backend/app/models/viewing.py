"""Tenant viewing requests, their retained history and logged address releases (SRS 20)."""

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
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

STATES = ("requested", "proposed", "confirmed", "declined", "cancelled", "completed", "no_show")
ACTIONS = ("request", "propose", "confirm", "decline", "cancel", "attended", "not_attended")


class Viewing(Base):
    __tablename__ = "viewings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "request_id"),
        CheckConstraint("tenant_id <> owner_id", name="participants"),
        CheckConstraint("state IN " + str(STATES), name="state"),
        CheckConstraint("proposed_by IN ('tenant','owner')", name="proposed_by"),
        # Open states carry no closing actor; closed states record who closed them.
        CheckConstraint(
            "(state IN ('requested','proposed','confirmed') AND closed_by IS NULL) OR "
            "(state NOT IN ('requested','proposed','confirmed') "
            "AND closed_by IN ('tenant','owner'))",
            name="closed_by",
        ),
        CheckConstraint("state <> 'requested' OR proposed_by = 'tenant'", name="requested"),
        CheckConstraint("version BETWEEN 1 AND 200", name="version"),
        Index("ix_viewings_tenant_time", "tenant_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), index=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    request_id: Mapped[uuid.UUID]
    state: Mapped[str] = mapped_column(String(9))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    proposed_by: Mapped[str] = mapped_column(String(6))
    closed_by: Mapped[str | None] = mapped_column(String(6))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ViewingEvent(Base):
    __tablename__ = "viewing_events"
    __table_args__ = (
        UniqueConstraint("viewing_id", "sequence", name="uq_viewing_events_sequence"),
        CheckConstraint("sequence BETWEEN 1 AND 200", name="sequence"),
        CheckConstraint("actor IN ('tenant','owner')", name="actor"),
        CheckConstraint("action IN " + str(ACTIONS), name="action"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    viewing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("viewings.id", ondelete="RESTRICT"))
    sequence: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String(6))
    action: Mapped[str] = mapped_column(String(12))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ViewingAddressReveal(Base):
    __tablename__ = "viewing_address_reveals"
    __table_args__ = (Index("ix_viewing_address_reveals_viewing", "viewing_id", "created_at"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    viewing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("viewings.id", ondelete="RESTRICT"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
