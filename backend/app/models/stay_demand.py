"""One optional short-stay question per account (Stays Stage 0, SRS-A-001).

Only the account, the answer and two times are kept. Staff see totals only.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

ANSWERS = ("need_now", "needed", "no", "private")


class StayDemandAnswer(Base):
    __tablename__ = "stay_demand_answers"
    __table_args__ = (
        CheckConstraint("answer IN ('need_now','needed','no','private')", name="answer"),
        CheckConstraint("changed_at >= answered_at", name="times"),
        Index("ix_stay_demand_answers_changed", "changed_at"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
    )
    answer: Mapped[str] = mapped_column(String(8))
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
