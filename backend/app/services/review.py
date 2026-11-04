"""Owner preliminary review: exact context, independent gates, no approval."""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.availability import RentalAvailability
from app.models.geography import PropertyLocation
from app.models.listing_details import ListingDetails
from app.models.media import MediaJob
from app.models.photo import PropertyPhoto
from app.models.property import Property
from app.models.rental import RentalOffer
from app.models.review import ListingReview, ReviewEvent
from app.schemas.review import ReviewCheck, ReviewDetail
from app.services import pilot
from app.services.availability import current_offer
from app.services.availability import detail as availability_detail
from app.services.listing_details import issues as details_issues
from app.services.rental import detail as rental_detail
from app.services.review_feedback import latest as latest_feedback
from app.services.review_feedback import summary as feedback_summary


def utc_now() -> datetime:
    return datetime.now(UTC)


def digest_context(values: dict) -> str:
    return hashlib.sha256(
        json.dumps(values, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def property_issues(parent: Property) -> list[str]:
    fields = (
        ("property_type", "Choose the property type."),
        ("bedrooms", "Record the number of bedrooms."),
        ("bathrooms", "Record the number of bathrooms."),
        ("furnishing", "Choose the furnishing."),
        ("area_description", "Enter the public area description."),
        ("description", "Enter the property description."),
        ("private_address", "Enter the private exact address."),
    )
    return [message for name, message in fields if getattr(parent, name) is None]


def check(key: str, label: str, issues: list[str], pending: str = "missing") -> ReviewCheck:
    return ReviewCheck(
        key=key, label=label, status=pending if issues else "complete", issues=issues
    )


@dataclass
class ReviewContext:
    response: ReviewDetail
    offer: RentalOffer | None
    availability: RentalAvailability | None
    record: ListingReview | None


async def load(database: AsyncSession, user: User, parent: Property, scanner: str) -> ReviewContext:
    from app.services.rejection import latest as latest_rejection

    offer = await current_offer(database, parent)
    declaration = (
        await database.get(RentalAvailability, offer.id, with_for_update=True)
        if offer is not None
        else None
    )
    history = list(
        (
            await database.scalars(
                select(PropertyPhoto)
                .where(PropertyPhoto.property_id == parent.id)
                .order_by(PropertyPhoto.id)
                .with_for_update()
            )
        ).all()
    )
    photos = [photo for photo in history if photo.state == "quarantined"]
    jobs = {
        job.photo_id: job
        for job in (
            await database.scalars(
                select(MediaJob)
                .where(MediaJob.photo_id.in_([photo.id for photo in photos]))
                .order_by(MediaJob.photo_id)
                .with_for_update()
            )
        ).all()
    }
    record = await database.get(ListingReview, parent.id, with_for_update=True)
    details = await database.get(ListingDetails, parent.id, with_for_update=True)
    location = await database.get(PropertyLocation, parent.id, with_for_update=True)
    pilot_record = await pilot.current(database)
    feedback = (
        feedback_summary(await latest_feedback(database, parent.id), record.version)
        if record is not None
        else None
    )
    now = utc_now()
    availability = availability_detail(parent, offer, declaration, now)
    terms = await rental_detail(database, offer) if offer is not None else None
    rejection = await latest_rejection(database, parent.id, record.version) if record else None
    coverage = await pilot.coverage(database, parent, location, pilot_record)
    requirements = [
        check("property_details", "Property details", property_issues(parent)),
        check(
            "rental_terms",
            "Saved rental offer and available-from date",
            []
            if terms is not None and terms.available_from is not None
            else ["Save rental terms with an available-from date."],
        ),
        check(
            "costs",
            "Complete move-in cost disclosures",
            terms.costs.issues
            if terms is not None
            else ["Save the rental terms and charge disclosures."],
        ),
        check(
            "availability",
            "Fresh available declaration",
            []
            if availability.fresh
            else ["Confirm that the unit is available after saving its current details and costs."],
        ),
    ]
    # Format 2 leaves availability out: weekly reconfirmation is not a content change.
    # Submission still needs fresh availability; publication re-checks it on every read.
    context = digest_context(
        {
            "format": 2,
            "pilot_revision": pilot_record.version if pilot_record else 0,
            "property_id": str(parent.id),
            "property_version": parent.version,
            "offer_id": str(offer.id) if offer is not None else None,
            "offer_version": offer.version if offer is not None else None,
            "owner_id": str(user.id),
            "owner_lifecycle_version": user.lifecycle_version,
            "email_verified_at": user.email_verified_at.isoformat()
            if user.email_verified_at
            else None,
            "phone_verified_at": user.phone_verified_at.isoformat()
            if user.phone_verified_at
            else None,
            # Retained history prevents upload/remove returning to an old digest.
            "photo_history": [[str(photo.id), photo.version, photo.state] for photo in history],
            "photos": [
                [
                    str(photo.id),
                    photo.version,
                    jobs[photo.id].version if photo.id in jobs else None,
                    jobs[photo.id].status if photo.id in jobs else None,
                    jobs[photo.id].derivative_digest if photo.id in jobs else None,
                ]
                for photo in photos
            ],
        }
    )
    active = parent.state == "draft" and offer is not None and offer.state == "draft"
    ready = active and all(item.status == "complete" for item in requirements)
    # A submitted request stays current while availability lapses or is reconfirmed.
    still_ready = active and all(
        item.status == "complete" for item in requirements if item.key != "availability"
    )
    state = record.state if record is not None else "draft"
    effective, reason = state, "not_submitted"
    if parent.state == "archived" or state == "archived":
        effective, reason = "archived", "archived"
    elif record is not None:
        if state == "draft":
            reason = "withdrawn"
        elif state == "rejected":
            reason = "rejected"
        elif record.context_digest != context:
            effective, reason = "draft", "changed"
        elif not still_ready:
            effective, reason = "draft", "not_ready"
        elif feedback is not None and feedback.is_latest_request:
            effective, reason = "changes_requested", "changes_requested"
        else:
            reason = "current"
    processed = bool(photos) and all(
        photo.id in jobs and jobs[photo.id].status == "ready" for photo in photos
    )
    processing_issues = (
        []
        if processed
        else [
            "Add property photographs; originals remain private."
            if not photos
            else "Photo processing is blocked until a real scanner is configured."
            if scanner == "unconfigured"
            else "Selected photographs are not all processed. Check their processing status."
        ]
    )
    publication = [
        check(
            "contacts",
            "Verified contact details",
            []
            if user.email_verified_at and user.phone_verified_at
            else ["Both email and phone confirmation are required before publication."],
        ),
        check(
            "photo_processing",
            "Photo processing records",
            processing_issues,
            "blocked" if photos and scanner == "unconfigured" else "pending",
        ),
        check(
            "photo_approval",
            "Photographs and listing approval",
            [
                "Processed files still require review; "
                "no photograph or listing approval is recorded."
            ],
            "pending",
        ),
        check(
            "coverage",
            "Approved pilot coverage",
            []
            if coverage.supported
            else [
                f"Pilot coverage is not ready ({coverage.reason}). "
                "An approved current area/category decision is required."
            ],
            "blocked",
        ),
        check(
            "preferences",
            "Recorded amenities and sharing choices",
            details_issues(details),
        ),
        check(
            "identity",
            "Identity evidence review",
            ["No identity review is recorded. An approved evidence procedure is required."],
            "pending",
        ),
        check(
            "authority",
            "Property-specific letting authority",
            ["No property-specific authority review is recorded."],
            "pending",
        ),
        check("visit", "Property visit", ["No reviewed property visit is recorded."], "pending"),
        check(
            "administrator",
            "Administrator approval of this version",
            [
                "A preliminary request is not an administrator approval. "
                "No publication decision is available."
            ],
            "pending",
        ),
    ]
    response = ReviewDetail(
        property_id=parent.id,
        version=record.version if record is not None else 0,
        state=state,
        effective_state=effective,
        change_request=feedback,
        rejection=rejection,
        reason=reason,
        context_digest=context,
        ready_for_submission=ready,
        can_submit=ready and effective != "submitted" and state != "archived",
        can_withdraw=active and state == "submitted",
        publication_eligible=False,
        submission_checks=requirements,
        publication_checks=publication,
        submitted_at=record.submitted_at if record is not None else None,
        submitted_property_version=record.property_version if record is not None else None,
        submitted_offer_version=record.offer_version if record is not None else None,
        submitted_availability_version=record.availability_version if record is not None else None,
        server_time=now,
        availability_expires_at=availability.expires_at,
    )
    return ReviewContext(response, offer, declaration, record)


def record_event(database: AsyncSession, record: ListingReview, user: User, action: str) -> None:
    database.add(
        ReviewEvent(
            property_id=record.property_id,
            actor_user_id=user.id,
            action=action,
            version=record.version,
            context_digest=record.context_digest,
            created_at=utc_now(),
        )
    )


async def archive(database: AsyncSession, parent: Property, user: User) -> None:
    record = await database.get(ListingReview, parent.id, with_for_update=True)
    if record is not None and record.state != "archived":
        record.state = "archived"
        record.version += 1
        record.updated_at = utc_now()
        record_event(database, record, user, "archived")
