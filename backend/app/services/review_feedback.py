"""Stable reason bits and private owner presentation; no free-text feedback."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.triage import ReviewChangeRequest
from app.schemas.review import ChangeReasonDetail, ChangeRequestSummary

# Persisted bit positions: append only in a separately migrated future version, never reorder.
REASONS = (
    (
        "property_details",
        "Property details",
        "Check the accommodation fields and property descriptions in your private draft.",
    ),
    ("rental_terms", "Rental terms", "Check the rent, upfront periods and available-from date."),
    (
        "cost_disclosures",
        "Cost disclosures",
        "Check all mandatory, optional and refundable charges and their conditions.",
    ),
    (
        "availability",
        "Availability",
        "Check the current unit status and explicitly reconfirm it when appropriate.",
    ),
    ("amenities", "Amenities", "Check each reported amenity; unknown answers remain incomplete."),
    (
        "sharing_choices",
        "Sharing choices",
        "Record each sharing choice explicitly. No is a complete answer.",
    ),
)


def reason_options() -> list[ChangeReasonDetail]:
    return [
        ChangeReasonDetail(code=code, label=label, guidance=guidance)
        for code, label, guidance in REASONS
    ]


def reason_mask(codes: list[str]) -> int:
    return sum(1 << index for index, item in enumerate(REASONS) if item[0] in codes)


async def latest(database: AsyncSession, property_id: uuid.UUID) -> ReviewChangeRequest | None:
    return await database.scalar(
        select(ReviewChangeRequest)
        .where(ReviewChangeRequest.property_id == property_id)
        .order_by(ReviewChangeRequest.review_version.desc())
        .limit(1)
    )


def summary(record: ReviewChangeRequest | None, review_version: int) -> ChangeRequestSummary | None:
    if record is None:
        return None
    return ChangeRequestSummary(
        review_version=record.review_version,
        is_latest_request=record.review_version == review_version,
        created_at=record.created_at,
        reasons=[
            item for index, item in enumerate(reason_options()) if record.reason_mask & (1 << index)
        ],
    )
