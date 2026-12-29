"""In-app notices, their queued email/SMS deliveries and per-account notice settings (F28)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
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

KINDS = (
    "enquiry_message",
    "viewing_requested",
    "viewing_updated",
    "viewing_reminder",
    "report_closed",
    "listing_suspended",
    "house_alert",
    "enquiry_waiting",
    "saved_gone",
    "saved_new_rent",
)
DELIVERY_STATES = ("pending", "sending", "sent", "failed", "cancelled")
ERRORS = (
    "account_inactive",
    "channel_disabled",
    "recipient_missing",
    "recipient_unsupported",
    "sink_failed",
)


class Notice(Base):
    __tablename__ = "notices"
    __table_args__ = (
        UniqueConstraint("user_id", "dedupe_key", name="uq_notices_dedupe"),
        CheckConstraint("kind IN " + str(KINDS), name="kind"),
        # Only a relative in-app path: never an origin, query or fragment. House alerts
        # (decision 228) link to one public house page.
        CheckConstraint(
            "link ~ '^/(account|landlord)/[a-z0-9/-]{1,72}$' OR "
            "link ~ '^/listings/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'",
            name="link",
        ),
        Index("ix_notices_user_time", "user_id", "created_at"),
        Index(
            "ix_notices_unread",
            "user_id",
            "kind",
            "link",
            postgresql_where=text("read_at IS NULL"),
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(17))
    link: Mapped[str] = mapped_column(String(80))
    dedupe_key: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NoticeDelivery(Base):
    __tablename__ = "notice_deliveries"
    __table_args__ = (
        UniqueConstraint("notice_id", "channel", name="uq_notice_deliveries_channel"),
        CheckConstraint("channel IN ('email','sms')", name="channel"),
        CheckConstraint("state IN " + str(DELIVERY_STATES), name="state"),
        CheckConstraint("attempts BETWEEN 0 AND 5", name="attempts"),
        CheckConstraint("manual_retries BETWEEN 0 AND 3", name="manual_retries"),
        CheckConstraint("last_error IS NULL OR last_error IN " + str(ERRORS), name="last_error"),
        CheckConstraint(
            "(state = 'sending') = (lease_token IS NOT NULL AND lease_expires_at IS NOT NULL)",
            name="lease",
        ),
        CheckConstraint("(state = 'sent') = (sent_at IS NOT NULL)", name="sent"),
        Index("ix_notice_deliveries_due", "state", "next_attempt_at"),
        Index("ix_notice_deliveries_updated", "updated_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    notice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("notices.id", ondelete="RESTRICT"))
    channel: Mapped[str] = mapped_column(String(5))
    state: Mapped[str] = mapped_column(String(9))
    attempts: Mapped[int] = mapped_column(Integer)
    manual_retries: Mapped[int] = mapped_column(Integer)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[uuid.UUID | None]
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(21))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (CheckConstraint("version BETWEEN 1 AND 1000", name="version"),)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
    )
    email: Mapped[bool] = mapped_column(Boolean)
    sms: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
