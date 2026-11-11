"""Checked public listing index and its change marks (F31, decision 177).

Both are derived data: a row is the result of the full publication check (apart from
pilot coverage, which reads apply live) and a mark says the listing changed since.
Database triggers write the marks (migration 0045), so no code path can skip them.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class PublicListingRow(Base):
    __tablename__ = "public_listings"
    __table_args__ = (
        CheckConstraint("publication_version BETWEEN 1 AND 1000", name="versions"),
        CheckConstraint(
            "(annual_rent_kobo IS NULL OR annual_rent_kobo >= 0) AND "
            "(move_in_kobo IS NULL OR move_in_kobo >= 0)",
            name="amounts",
        ),
        Index("ix_public_listings_approved", "approved_at", "property_id"),
        Index("ix_public_listings_move_in", "move_in_kobo", "property_id"),
        Index("ix_public_listings_checked_at", "checked_at"),
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="CASCADE"), primary_key=True
    )
    publication_version: Mapped[int] = mapped_column(Integer)
    location_node_id: Mapped[uuid.UUID] = mapped_column()
    location_kind: Mapped[str] = mapped_column(String(24))
    location_parent_id: Mapped[uuid.UUID | None] = mapped_column()
    property_type: Mapped[str | None] = mapped_column(String(20))
    bedrooms: Mapped[int | None] = mapped_column(Integer)
    furnishing: Mapped[str | None] = mapped_column(String(20))
    annual_rent_kobo: Mapped[int | None] = mapped_column(BigInteger)
    move_in_kobo: Mapped[int | None] = mapped_column(BigInteger)
    available_from: Mapped[date | None] = mapped_column(Date)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    listing: Mapped[dict] = mapped_column(JSONB)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PublicListingChange(Base):
    __tablename__ = "public_listing_changes"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    property_id: Mapped[uuid.UUID] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
