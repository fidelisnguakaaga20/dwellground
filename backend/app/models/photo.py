"""Private, unscanned originals. There is deliberately no clean/published state."""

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


class PropertyPhoto(Base):
    __tablename__ = "property_photos"
    __table_args__ = (
        UniqueConstraint("property_id", "request_id"),
        CheckConstraint("state IN ('quarantined', 'removed', 'withdrawn')", name="valid_state"),
        CheckConstraint("version > 0", name="positive_version"),
        CheckConstraint("byte_size BETWEEN 1 AND 10485760", name="bounded_size"),
        CheckConstraint(
            "width BETWEEN 1 AND 12000 AND height BETWEEN 1 AND 12000 "
            "AND width * height <= 24000000",
            name="bounded_dimensions",
        ),
        CheckConstraint("image_format IN ('JPEG', 'PNG', 'WEBP')", name="valid_format"),
        CheckConstraint("length(content_digest) = 64", name="valid_digest"),
        CheckConstraint(
            "(state = 'quarantined' AND withdrawn_at IS NULL) OR "
            "(state <> 'quarantined' AND withdrawn_at IS NOT NULL)",
            name="paired_withdrawal",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), index=True
    )
    request_id: Mapped[uuid.UUID] = mapped_column()
    state: Mapped[str] = mapped_column(
        String(16), default="quarantined", server_default="quarantined"
    )
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    byte_size: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    image_format: Mapped[str] = mapped_column(String(4))
    content_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PhotoEvent(Base):
    __tablename__ = "photo_events"
    __table_args__ = (
        UniqueConstraint("photo_id", "version"),
        CheckConstraint("version > 0", name="positive_version"),
        CheckConstraint("action IN ('uploaded', 'removed', 'withdrawn')", name="valid_action"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    photo_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("property_photos.id", ondelete="RESTRICT")
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
