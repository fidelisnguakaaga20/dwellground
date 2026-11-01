"""Private physical-unit drafts; no rental offer or public eligibility exists yet."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class LandlordActivation(Base):
    __tablename__ = "landlord_activations"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Property(Base):
    __tablename__ = "properties"
    __table_args__ = (
        UniqueConstraint("owner_id", "request_id"),
        CheckConstraint("length(btrim(label)) BETWEEN 2 AND 100", name="valid_label"),
        CheckConstraint("state IN ('draft', 'archived')", name="valid_state"),
        CheckConstraint("version > 0", name="positive_version"),
        CheckConstraint(
            "property_type IS NULL OR property_type IN ('self_contained', 'flat', 'house')",
            name="valid_property_type",
        ),
        CheckConstraint("bedrooms IS NULL OR bedrooms BETWEEN 0 AND 50", name="valid_bedrooms"),
        CheckConstraint("bathrooms IS NULL OR bathrooms BETWEEN 0 AND 50", name="valid_bathrooms"),
        CheckConstraint(
            "furnishing IS NULL OR furnishing IN ('unfurnished', 'semi_furnished', 'furnished')",
            name="valid_furnishing",
        ),
        CheckConstraint(
            "(state = 'draft' AND archived_at IS NULL) OR "
            "(state = 'archived' AND archived_at IS NOT NULL)",
            name="paired_archive",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    request_id: Mapped[uuid.UUID] = mapped_column()
    creation_digest: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(100))
    property_type: Mapped[str | None] = mapped_column(String(20))
    bedrooms: Mapped[int | None] = mapped_column(Integer)
    bathrooms: Mapped[int | None] = mapped_column(Integer)
    furnishing: Mapped[str | None] = mapped_column(String(20))
    area_description: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(2000))
    private_address: Mapped[str | None] = mapped_column(String(500))
    state: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PropertyEvent(Base):
    __tablename__ = "property_events"
    __table_args__ = (
        UniqueConstraint("property_id", "version"),
        CheckConstraint("action IN ('created', 'updated', 'archived')", name="valid_action"),
        CheckConstraint("version > 0", name="positive_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("properties.id", ondelete="RESTRICT"))
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
