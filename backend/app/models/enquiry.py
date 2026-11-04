"""Tenant enquiries, immutable messages and logged phone/WhatsApp reveals."""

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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ListingEnquiry(Base):
    __tablename__ = "listing_enquiries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "request_id"),
        CheckConstraint("tenant_id <> owner_id", name="participants"),
        CheckConstraint(
            "(state = 'open' AND closed_by IS NULL) OR "
            "(state = 'closed' AND closed_by IN ('tenant','owner'))",
            name="state",
        ),
        CheckConstraint(
            "version BETWEEN 1 AND 1000 AND message_count BETWEEN 1 AND 50 AND "
            "tenant_read_count BETWEEN 0 AND message_count AND "
            "owner_read_count BETWEEN 0 AND message_count",
            name="counts",
        ),
        # One open enquiry per tenant and listing; closed ones are kept.
        Index(
            "ix_listing_enquiries_one_open",
            "tenant_id",
            "property_id",
            unique=True,
            postgresql_where=text("state = 'open'"),
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), index=True
    )
    # The (tenant_id, request_id) unique constraint also serves tenant lookups.
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    request_id: Mapped[uuid.UUID]
    state: Mapped[str] = mapped_column(String(6))
    closed_by: Mapped[str | None] = mapped_column(String(6))
    version: Mapped[int] = mapped_column(Integer)
    message_count: Mapped[int] = mapped_column(Integer)
    tenant_read_count: Mapped[int] = mapped_column(Integer)
    owner_read_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EnquiryMessage(Base):
    __tablename__ = "enquiry_messages"
    __table_args__ = (
        UniqueConstraint("enquiry_id", "sequence", name="uq_enquiry_messages_sequence"),
        UniqueConstraint("enquiry_id", "request_id", name="uq_enquiry_messages_request"),
        CheckConstraint("sequence BETWEEN 1 AND 50", name="sequence"),
        CheckConstraint("author IN ('tenant','owner')", name="author"),
        CheckConstraint("char_length(body) BETWEEN 2 AND 1000", name="body"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    enquiry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("listing_enquiries.id", ondelete="RESTRICT")
    )
    sequence: Mapped[int] = mapped_column(Integer)
    author: Mapped[str] = mapped_column(String(6))
    request_id: Mapped[uuid.UUID]
    body: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ContactReveal(Base):
    __tablename__ = "contact_reveals"
    __table_args__ = (
        CheckConstraint("channel IN ('phone','whatsapp')", name="channel"),
        CheckConstraint("tenant_id <> owner_id", name="participants"),
        Index("ix_contact_reveals_tenant_time", "tenant_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), index=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    channel: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
