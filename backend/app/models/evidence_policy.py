"""Retained evidence policy metadata, separately permissioned from file access."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class EvidencePolicyRevision(Base):
    __tablename__ = "evidence_policy_revisions"
    __table_args__ = (
        CheckConstraint(
            "version BETWEEN 1 AND 1000 AND ((version = 1 AND previous_version IS NULL) OR "
            "(version > 1 AND previous_version IS NOT NULL AND previous_version = version - 1))",
            name="revision_chain",
        ),
        CheckConstraint(
            "jsonb_typeof(content) = 'object' AND octet_length(content::text) <= 8192",
            name="bounded_content",
        ),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    previous_version: Mapped[int | None] = mapped_column(
        ForeignKey("evidence_policy_revisions.version", ondelete="RESTRICT")
    )
    content: Mapped[dict] = mapped_column(JSONB)
    digest: Mapped[str] = mapped_column(String(64))
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EvidencePolicyHead(Base):
    __tablename__ = "evidence_policy_head"
    __table_args__ = (CheckConstraint("id = 1 AND version > 0", name="single_head"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    version: Mapped[int] = mapped_column(
        ForeignKey("evidence_policy_revisions.version", ondelete="RESTRICT")
    )
