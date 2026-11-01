"""Owner-reported amenities and sharing choices; no disclosure authorization endpoint."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

AMENITIES = (
    "water_supply",
    "electricity_connection",
    "parking",
    "fenced_compound",
    "security_presence",
    "internet_connection",
)


class ListingDetails(Base):
    __tablename__ = "listing_details"
    __table_args__ = (
        CheckConstraint("version > 0", name="positive_version"),
        *(
            CheckConstraint(f"{name} IN ('unknown', 'present', 'absent')", name=f"valid_{name}")
            for name in AMENITIES
        ),
    )

    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer)
    water_supply: Mapped[str] = mapped_column(String(8))
    electricity_connection: Mapped[str] = mapped_column(String(8))
    parking: Mapped[str] = mapped_column(String(8))
    fenced_compound: Mapped[str] = mapped_column(String(8))
    security_presence: Mapped[str] = mapped_column(String(8))
    internet_connection: Mapped[str] = mapped_column(String(8))
    share_phone: Mapped[bool | None] = mapped_column(Boolean)
    share_whatsapp: Mapped[bool | None] = mapped_column(Boolean)
    share_viewing_address: Mapped[bool | None] = mapped_column(Boolean)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ListingDetailsEvent(Base):
    __tablename__ = "listing_details_events"
    __table_args__ = (
        CheckConstraint("version > 0 AND property_version > 0", name="positive_versions"),
        UniqueConstraint("property_id", "version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("listing_details.property_id", ondelete="RESTRICT"), index=True
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    version: Mapped[int] = mapped_column(Integer)
    property_version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
