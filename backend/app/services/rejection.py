"""Operational denial, never identity, authority or publication verification."""

from fastapi import HTTPException
from sqlalchemy import select

from app.models.rejection import ReviewRejection
from app.models.review import ListingReview
from app.schemas.review import RejectionReasonDetail, RejectionSummary
from app.services import assignment, review

REASONS = (
    (
        "capacity",
        "Current service capacity",
        "This request could not be taken forward with current review capacity. "
        "You may submit a new request when ready.",
    ),
    (
        "unsupported_request",
        "Unsupported review request",
        "This request could not be processed by the current preliminary review service. "
        "Check the service requirements before submitting again.",
    ),
    (
        "duplicate_request",
        "Duplicate request",
        "This request was identified as a duplicate. "
        "Check your existing drafts before submitting another request.",
    ),
)


def reason_options():
    return [
        RejectionReasonDetail(code=code, label=label, guidance=guidance)
        for code, label, guidance in REASONS
    ]


async def latest(database, property_id, version):
    record = await database.scalar(
        select(ReviewRejection)
        .where(ReviewRejection.property_id == property_id)
        .order_by(ReviewRejection.decision_version.desc())
        .limit(1)
    )
    if record is None:
        return None
    return RejectionSummary(
        source_version=record.source_version,
        decision_version=record.decision_version,
        is_current_request=record.decision_version == version,
        created_at=record.created_at,
        reason=next(item for item in reason_options() if item.code == record.reason),
    )


async def reject(database, actor, current, reason):
    record = await database.get(ListingReview, current.property_id, with_for_update=True)
    now = review.utc_now()
    if current.availability_expires_at is None or now >= current.availability_expires_at:
        raise HTTPException(409, "Availability expired. Reload current checks.")
    source = record.version
    record.version += 1
    record.state = "rejected"
    record.updated_at = now
    review.record_event(database, record, actor, "rejected")
    # Flush the referenced decision event before inserting its restrictive FK.
    await database.flush()
    database.add(
        ReviewRejection(
            property_id=record.property_id,
            source_version=source,
            decision_version=record.version,
            actor_user_id=actor.id,
            context_digest=record.context_digest,
            reason=reason,
            created_at=now,
        )
    )
    await assignment.cancel_lifecycle(database, record.property_id, actor, "review_rejected")
    await database.flush()
    return await latest(database, record.property_id, record.version)
