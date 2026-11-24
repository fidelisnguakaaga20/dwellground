"""Owner-published listings (SRS-A-003, decision 204).

The owner lists their own house after confirming it is theirs to let; it is public while
every listing requirement still holds, read on every check. Staff can remove a listing,
after which only staff can act on it. History is append-only.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

DECLARATION = "own_or_authorised_v1"
REMOVAL_REASONS = ("report_under_review", "evidence_concern", "policy_breach")


class OwnerListing(Base):
    __tablename__ = "owner_listings"
    __table_args__ = (
        CheckConstraint("state IN ('listed', 'unlisted', 'removed')", name="state"),
        CheckConstraint("version BETWEEN 1 AND 1000", name="version"),
        CheckConstraint(
            "(state = 'removed' AND removed_reason IN "
            "('report_under_review', 'evidence_concern', 'policy_breach')) OR "
            "(state <> 'removed' AND removed_reason IS NULL)",
            name="removal",
        ),
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), primary_key=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    state: Mapped[str] = mapped_column(String(8))
    version: Mapped[int] = mapped_column(Integer)
    removed_reason: Mapped[str | None] = mapped_column(String(24))
    listed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OwnerListingEvent(Base):
    __tablename__ = "owner_listing_events"
    __table_args__ = (
        UniqueConstraint("property_id", "version"),
        CheckConstraint("version BETWEEN 1 AND 1000", name="version"),
        CheckConstraint(
            "(action = 'listed' AND declaration = 'own_or_authorised_v1' AND reason IS NULL) OR "
            "(action IN ('unlisted', 'restored') AND declaration IS NULL AND reason IS NULL) OR "
            "(action = 'removed' AND declaration IS NULL AND reason IN "
            "('report_under_review', 'evidence_concern', 'policy_breach'))",
            name="action",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("owner_listings.property_id", ondelete="RESTRICT"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(8))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    declaration: Mapped[str | None] = mapped_column(String(32))
    reason: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
