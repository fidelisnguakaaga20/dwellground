"""Immutable provisional geography; no coverage approval or exact locations."""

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


class GeographyNode(Base):
    __tablename__ = "geography_nodes"
    __table_args__ = (
        UniqueConstraint("id", "kind"),
        UniqueConstraint("parent_id", "label_key", postgresql_nulls_not_distinct=True),
        ForeignKeyConstraint(
            ["parent_id", "parent_kind"],
            ["geography_nodes.id", "geography_nodes.kind"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "(kind = 'country' AND parent_id IS NULL AND parent_kind IS NULL) OR "
            "(parent_id IS NOT NULL AND parent_kind IS NOT NULL AND ("
            "(kind = 'region' AND parent_kind = 'country') OR "
            "(kind = 'administrative_unit' AND parent_kind = 'region') OR "
            "(kind = 'neighborhood' AND parent_kind IN ('region','administrative_unit')) OR "
            "(kind = 'locality' AND parent_kind = 'neighborhood')))",
            name="valid_hierarchy",
        ),
        CheckConstraint(
            "length(label) BETWEEN 2 AND 80 AND length(label_key) BETWEEN 2 AND 160",
            name="bounded_labels",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    parent_kind: Mapped[str | None] = mapped_column(String(24))
    kind: Mapped[str] = mapped_column(String(24))
    label: Mapped[str] = mapped_column(String(80))
    label_key: Mapped[str] = mapped_column(String(160))
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PropertyLocation(Base):
    __tablename__ = "property_locations"
    __table_args__ = (
        CheckConstraint("version > 0", name="positive_version"),
        CheckConstraint(
            "(node_id IS NULL AND node_kind IS NULL) OR "
            "(node_id IS NOT NULL AND node_kind IS NOT NULL "
            "AND node_kind IN ('neighborhood','locality'))",
            name="selectable_area",
        ),
        ForeignKeyConstraint(
            ["node_id", "node_kind"],
            ["geography_nodes.id", "geography_nodes.kind"],
            ondelete="RESTRICT",
        ),
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), primary_key=True
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column()
    node_kind: Mapped[str | None] = mapped_column(String(24))
    version: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PropertyLocationEvent(Base):
    __tablename__ = "property_location_events"
    __table_args__ = (
        CheckConstraint("version > 0 AND property_version > 0", name="positive_versions"),
        UniqueConstraint("property_id", "version"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("property_locations.property_id", ondelete="RESTRICT"), index=True
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    version: Mapped[int] = mapped_column(Integer)
    property_version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
