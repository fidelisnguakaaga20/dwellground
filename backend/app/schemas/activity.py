"""Staff activity view: who wanted which house and how far it went (decision 225).

Only the house, the dates and yes/no stages are shown: never message text, names,
phone numbers or emails.
"""

import uuid
from datetime import datetime
from typing import Literal

from app.schemas.auth import EmptyInput
from app.schemas.report import OutcomeLabel

ViewingStage = Literal["none", "asked", "booked", "done", "did_not_happen"]


class ActivityItem(EmptyInput):
    enquiry_id: uuid.UUID
    property_id: uuid.UUID
    area: str | None
    property_type: str | None
    bedrooms: int | None
    contacted_at: datetime
    owner_replied: bool
    viewing: ViewingStage
    rental: OutcomeLabel


class ActivityTotals(EmptyInput):
    contacts: int
    owner_replied: int
    viewings_booked: int
    rentals_agreed: int


class ActivityList(EmptyInput):
    items: list[ActivityItem]
    totals: ActivityTotals
