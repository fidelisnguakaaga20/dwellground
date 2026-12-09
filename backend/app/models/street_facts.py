"""Owners' answers about the house and its street, and renters' checks of them (SRS-A-004).

Answers are the owner's own, unchecked by DWELLGROUND. A renter who attended a viewing may
say once per answer whether it was right; changing an answer deletes the checks given for it.
"""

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

# Each question and its answers; "unknown" ("Not sure") is always allowed as well.
FACTS = {
    "road": ("tarred_good", "tarred_bad", "untarred"),
    "car_access": ("all_year", "dry_season", "no"),
    "transport_stop": ("on_street", "short_walk", "far"),
    "market": ("short_walk", "far"),
    "water_source": ("borehole", "well", "public_tap", "vendor", "none"),
    "power": ("mostly_on", "on_and_off", "mostly_off"),
    "prepaid_meter": ("yes", "no"),
    "street_flooding": ("often", "sometimes", "not_seen"),
}


def allowed(name: str) -> str:
    return str(("unknown", *FACTS[name]))


class StreetFacts(Base):
    __tablename__ = "street_facts"
    __table_args__ = (
        CheckConstraint("version BETWEEN 1 AND 1000", name="version"),
        *(CheckConstraint(f"{name} IN {allowed(name)}", name=name) for name in FACTS),
    )

    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer)
    road: Mapped[str] = mapped_column(String(12))
    car_access: Mapped[str] = mapped_column(String(12))
    transport_stop: Mapped[str] = mapped_column(String(12))
    market: Mapped[str] = mapped_column(String(12))
    water_source: Mapped[str] = mapped_column(String(12))
    power: Mapped[str] = mapped_column(String(12))
    prepaid_meter: Mapped[str] = mapped_column(String(12))
    street_flooding: Mapped[str] = mapped_column(String(12))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StreetFactCheck(Base):
    __tablename__ = "street_fact_checks"
    __table_args__ = (
        # One check per renter, house and question, whatever the number of viewings.
        UniqueConstraint("property_id", "user_id", "fact"),
        CheckConstraint("fact IN " + str(tuple(FACTS)), name="fact"),
        CheckConstraint("answer <> 'unknown'", name="answer"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # The unique constraint above already indexes property_id first.
    property_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("properties.id", ondelete="RESTRICT"))
    viewing_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("viewings.id", ondelete="RESTRICT"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    fact: Mapped[str] = mapped_column(String(16))
    answer: Mapped[str] = mapped_column(String(12))  # the owner's answer that was checked
    agrees: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
