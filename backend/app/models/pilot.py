"""Monotonic pilot head and retained decision revisions."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class PilotRevision(Base):
    __tablename__ = "pilot_revisions"
    __table_args__ = (
        CheckConstraint(
            "version > 0 AND ((version = 1 AND previous_version IS NULL) OR "
            "(version > 1 AND previous_version IS NOT NULL "
            "AND previous_version = version - 1))",
            name="revision_chain",
        ),
        CheckConstraint(
            "(second_area_id IS NULL OR first_area_id IS NOT NULL) "
            "AND (first_area_id IS NULL OR region_id IS NOT NULL)",
            name="area_dependencies",
        ),
        CheckConstraint(
            "first_area_id IS NULL OR second_area_id IS NULL OR first_area_id <> second_area_id",
            name="distinct_areas",
        ),
        CheckConstraint(
            "jsonb_typeof(content) = 'object' AND octet_length(content::text) <= 8192",
            name="bounded_content",
        ),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    previous_version: Mapped[int | None] = mapped_column(
        ForeignKey("pilot_revisions.version", ondelete="RESTRICT")
    )
    region_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("geography_nodes.id", ondelete="RESTRICT")
    )
    first_area_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("geography_nodes.id", ondelete="RESTRICT")
    )
    second_area_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("geography_nodes.id", ondelete="RESTRICT")
    )
    content: Mapped[dict] = mapped_column(JSONB)
    digest: Mapped[str] = mapped_column(String(64))
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PilotHead(Base):
    __tablename__ = "pilot_head"
    __table_args__ = (CheckConstraint("id = 1 AND version > 0", name="single_head"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    version: Mapped[int] = mapped_column(ForeignKey("pilot_revisions.version", ondelete="RESTRICT"))
