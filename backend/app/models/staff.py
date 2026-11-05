"""Append-only history of staff administration (F28). No credential data is stored."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

OPERATIONAL_ROLES = ("administrator", "property_verifier", "field_reporter")
STAFF_ACTIONS = (
    "invited",
    "invite_resent",
    "role_changed",
    "suspended",
    "reactivated",
    "mfa_reset",
)
STAFF_REASONS = (
    "new_staff",
    "role_change",
    "lost_device",
    "security_review",
    "policy_review",
    "left_team",
)


def _values(values) -> str:
    return ", ".join(repr(value) for value in values)


class StaffEvent(Base):
    __tablename__ = "staff_events"
    __table_args__ = (
        CheckConstraint(f"action IN ({_values(STAFF_ACTIONS)})", name="valid_action"),
        CheckConstraint(f"reason IN ({_values(STAFF_REASONS)})", name="valid_reason"),
        CheckConstraint(
            f"role IN ({_values(OPERATIONAL_ROLES)}) AND "
            f"(previous_role IS NULL OR previous_role IN ({_values(OPERATIONAL_ROLES)}))",
            name="operational_roles",
        ),
        CheckConstraint(
            "(action = 'role_changed') = (previous_role IS NOT NULL AND previous_role <> role)",
            name="role_change_shape",
        ),
        CheckConstraint("actor_id <> user_id", name="not_self"),
        CheckConstraint("version > 0", name="positive_version"),
        UniqueConstraint("user_id", "version"),
        UniqueConstraint("actor_id", "request_id", name="uq_staff_events_request"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    request_id: Mapped[uuid.UUID] = mapped_column()
    action: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(20))
    previous_role: Mapped[str | None] = mapped_column(String(32))
    role: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
