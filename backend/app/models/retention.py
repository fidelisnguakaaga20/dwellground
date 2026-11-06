"""Records of scheduled deletions (F29 second delivery, step 2; decision 155).

A file deleted under the retention schedule keeps its name, size and digest here, so
recovery checks can tell a scheduled deletion from damage. A retired listing keeps a
marker saying which rule removed its details; the review outcome stays in its own tables.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

ERASURE_CATEGORIES = ("evidence", "visit_photos", "listing_photos")
RETIREMENT_RULES = ("drafts", "rejected", "listings")


def _values(values) -> str:
    return ", ".join(repr(value) for value in values)


class MediaErasure(Base):
    __tablename__ = "media_erasures"
    __table_args__ = (
        CheckConstraint(
            "path ~ '^(originals|evidence)/[a-f0-9]{32}[.]quarantine$' OR "
            "path ~ '^(derivatives|evidence_derivatives)/[a-f0-9]{32}[.]webp$'",
            name="valid_path",
        ),
        CheckConstraint(f"category IN ({_values(ERASURE_CATEGORIES)})", name="valid_category"),
        CheckConstraint("byte_size BETWEEN 0 AND 10485760", name="bounded_bytes"),
        CheckConstraint("content_digest ~ '^[a-f0-9]{64}$'", name="valid_digest"),
    )
    path: Mapped[str] = mapped_column(String(80), primary_key=True)
    category: Mapped[str] = mapped_column(String(16))
    byte_size: Mapped[int] = mapped_column(Integer)
    content_digest: Mapped[str] = mapped_column(String(64))
    erased_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PropertyRetirement(Base):
    __tablename__ = "property_retirements"
    __table_args__ = (CheckConstraint(f"rule IN ({_values(RETIREMENT_RULES)})", name="valid_rule"),)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), primary_key=True
    )
    rule: Mapped[str] = mapped_column(String(12))
    retired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
