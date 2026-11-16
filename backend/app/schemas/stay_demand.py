"""Short-stay question shapes (Stays Stage 0). Staff shapes carry totals only, never account ids."""

from datetime import date, datetime
from typing import Literal

from app.schemas.auth import EmptyInput

Answer = Literal["need_now", "needed", "no", "private"]


class StayDemandInput(EmptyInput):
    answer: Answer


class StayDemandView(EmptyInput):
    answer: Answer | None
    answered_at: datetime | None
    changed_at: datetime | None


class StayDemandWeek(EmptyInput):
    week_starting: date
    need_now: int
    needed: int
    no: int
    private: int


class StayDemandCounts(EmptyInput):
    total: int
    need_now: int
    needed: int
    no: int
    private: int
    weeks: list[StayDemandWeek]
