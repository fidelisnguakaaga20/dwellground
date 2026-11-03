"""Agreed verifier compensation and payment status; metadata only, never money movement."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class VerificationCompensation(Base):
    __tablename__ = "verification_compensations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["property_id", "assignment_version"],
            [
                "verification_assignment_events.property_id",
                "verification_assignment_events.version",
            ],
            ondelete="RESTRICT",
        ),
        CheckConstraint("version BETWEEN 1 AND 4 AND assignment_version > 1", name="versions"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )
    property_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    assignment_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    digest: Mapped[str] = mapped_column(String(64))


class VerificationCompensationEvent(Base):
    __tablename__ = "verification_compensation_events"
    __table_args__ = (
        UniqueConstraint("property_id", "assignment_version", "version"),
        ForeignKeyConstraint(
            ["property_id", "assignment_version"],
            [
                "verification_compensations.property_id",
                "verification_compensations.assignment_version",
            ],
            ondelete="RESTRICT",
        ),
        CheckConstraint("version BETWEEN 1 AND 4 AND assignment_version > 1", name="versions"),
        CheckConstraint(
            "action IN ('agreed','acknowledged','approved','withheld','paid') AND "
            "(version = 1) = (action = 'agreed')",
            name="action",
        ),
        CheckConstraint(
            "currency = 'NGN' AND amount_kobo BETWEEN 100 AND 100000000 AND "
            "mod(amount_kobo, 100) = 0",
            name="amount",
        ),
        CheckConstraint(
            "verifier_id <> assigner_id AND ((action = 'acknowledged' AND actor_id = "
            "verifier_id) OR (action <> 'acknowledged' AND actor_id = assigner_id))",
            name="actors",
        ),
        CheckConstraint(
            "((action = 'withheld') = (withhold_reason IS NOT NULL)) AND (withhold_reason IS "
            "NULL OR withhold_reason IN ('duplicate_submission','fabricated_evidence',"
            "'incomplete_work','duty_cancelled')) AND ((action = 'paid') = (payment_reference "
            "IS NOT NULL)) AND (payment_reference IS NULL OR payment_reference ~ "
            "'^[A-Za-z0-9-]{6,40}$')",
            name="shape",
        ),
        CheckConstraint(
            "(version = 1 AND previous_digest IS NULL) OR (version > 1 AND previous_digest ~ "
            "'^[0-9a-f]{64}$')",
            name="history_link",
        ),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(index=True)
    assignment_version: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer)
    verifier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    assigner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(12))
    amount_kobo: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    withhold_reason: Mapped[str | None] = mapped_column(String(24))
    payment_reference: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    previous_digest: Mapped[str | None] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))
