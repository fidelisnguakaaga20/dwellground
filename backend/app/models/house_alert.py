"""Renters' new-house alerts (decision 228): an area, a type and a top yearly rent, all
optional, for at most 90 days. Nothing else about the renter is kept here."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

TYPES = ("self_contained", "flat", "house")


class HouseAlert(Base):
    __tablename__ = "house_alerts"
    __table_args__ = (
        CheckConstraint(
            "property_type IS NULL OR property_type IN " + str(TYPES), name="property_type"
        ),
        CheckConstraint(
            "max_annual_rent_kobo IS NULL OR "
            "(max_annual_rent_kobo > 0 AND max_annual_rent_kobo <= 100000000000000)",
            name="max_rent",
        ),
        CheckConstraint("expires_at > created_at", name="expiry"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("geography_nodes.id", ondelete="RESTRICT")
    )
    property_type: Mapped[str | None] = mapped_column(String(20))
    max_annual_rent_kobo: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
