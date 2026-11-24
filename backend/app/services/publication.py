"""Exact-version approval; publication eligibility is recomputed on every read."""

from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.auth import User
from app.models.availability import RentalAvailability
from app.models.geography import PropertyLocation
from app.models.listing_details import ListingDetails
from app.models.media import MediaJob
from app.models.owner_listing import OwnerListing
from app.models.photo import PropertyPhoto
from app.models.property import Property
from app.models.publication import ListingPublication, ListingPublicationEvent
from app.models.rental import RentalOffer
from app.models.review import ListingReview
from app.models.verification_finding import VerificationFinding
from app.schemas.publication import PublicationReview, PublicationStatus
from app.services import evidence_access as access
from app.services import pilot
from app.services import verification_finding as findings
from app.services.availability import detail as availability_detail
from app.services.compensation import enabled
from app.services.listing_details import issues as details_issues

CHECKS = {
    "identity": "identity_version",
    "letting_authority": "authority_version",
    "photo_location": "photo_version",
    "property_visit": "visit_version",
}
SNAPSHOT = (
    "owner_id",
    "review_version",
    "context_digest",
    "property_version",
    "offer_id",
    "offer_version",
    "assignment_version",
    *CHECKS.values(),
    "photo_digest",
)
HASH_FIELDS = (
    "property_id",
    "version",
    "action",
    "suspend_reason",
    "actor_id",
    *SNAPSHOT,
    "created_at",
    "previous_digest",
)


def now():
    return datetime.now(UTC)


def digest(event):
    values = {name: getattr(event, name) for name in HASH_FIELDS}
    values["created_at"] = event.created_at.astimezone(UTC).isoformat()
    return access.digest(values)


def supports(event, timestamp):
    """A passed check: an accepted, unexpired "Supports further review" finding."""
    return (
        event.action == "accepted"
        and event.outcome == "supports_review"
        and timestamp < event.expires_at
    )


async def photos(database, property_id):
    """Digest of the selected photograph set and whether every one is processed."""
    selected = list(
        (
            await database.scalars(
                select(PropertyPhoto)
                .where(
                    PropertyPhoto.property_id == property_id, PropertyPhoto.state == "quarantined"
                )
                .order_by(PropertyPhoto.id)
            )
        ).all()
    )
    jobs = {
        job.photo_id: job
        for job in (
            await database.scalars(
                select(MediaJob).where(MediaJob.photo_id.in_([photo.id for photo in selected]))
            )
        ).all()
    }
    rows = [
        [
            str(photo.id),
            photo.version,
            jobs[photo.id].status if photo.id in jobs else None,
            jobs[photo.id].derivative_digest if photo.id in jobs else None,
        ]
        for photo in selected
    ]
    processed = bool(rows) and all(row[2] == "ready" for row in rows)
    return access.digest(rows), processed


async def eligibility(database, parent, snapshot, timestamp):
    """Reasons the snapshot is not publishable now; empty means publicly eligible."""
    reasons = []
    owner = await database.get(User, parent.owner_id)
    if not (
        owner
        and owner.id == snapshot["owner_id"]
        and owner.status == "active"
        and owner.email_verified_at
        and owner.phone_verified_at
    ):
        reasons.append("owner")
    record = await database.get(ListingReview, parent.id)
    if not (
        record and record.state == "submitted" and record.version == snapshot["review_version"]
    ):
        reasons.append("review")
    offer = await database.get(RentalOffer, snapshot["offer_id"])
    if not (
        parent.state == "draft"
        and parent.version == snapshot["property_version"]
        and offer
        and offer.property_id == parent.id
        and offer.state == "draft"
        and offer.version == snapshot["offer_version"]
    ):
        reasons.append("changed")
    # SRS 15 requires listing details; F13 submission never did, so check them here.
    if details_issues(await database.get(ListingDetails, parent.id)):
        reasons.append("details")
    selected, processed = await photos(database, parent.id)
    if not processed or selected != snapshot["photo_digest"]:
        reasons.append("photos")
    for category, field in CHECKS.items():
        head = await database.get(VerificationFinding, (parent.id, category))
        try:
            event = await findings.history(database, head) if head else None
        except HTTPException:
            event = None
        if not (
            event
            and head.version == snapshot[field]
            and event.assignment_version == snapshot["assignment_version"]
            and event.review_version == snapshot["review_version"]
            and supports(event, timestamp)
        ):
            reasons.append("checks")
            break
    location = await database.get(PropertyLocation, parent.id)
    coverage = await pilot.coverage(database, parent, location, await pilot.current(database))
    if not coverage.supported:
        reasons.append("coverage")
    declaration = await database.get(RentalAvailability, offer.id) if offer else None
    if offer is None or not availability_detail(parent, offer, declaration, timestamp).fresh:
        reasons.append("availability")
    return reasons


async def history(database, head):
    events = list(
        (
            await database.scalars(
                select(ListingPublicationEvent)
                .where(ListingPublicationEvent.property_id == head.property_id)
                .order_by(ListingPublicationEvent.version)
                .limit(1001)
            )
        ).all()
    )
    if not events or len(events) != head.version:
        raise HTTPException(503, "Publication history is unavailable.")
    previous = None
    for number, event in enumerate(events, 1):
        valid = (
            event.version == number
            and event.digest == digest(event)
            and event.previous_digest == (previous.digest if previous else None)
            and (previous is None or previous.created_at <= event.created_at)
            and (event.action == "approved") == (event.suspend_reason is None)
        )
        if event.action == "suspended":
            valid = (
                valid
                and previous is not None
                and previous.action == "approved"
                and all(getattr(event, key) == getattr(previous, key) for key in SNAPSHOT)
            )
        if not valid:
            raise HTTPException(503, "Publication history is unavailable.")
        previous = event
    if previous.digest != head.digest:
        raise HTTPException(503, "Publication history is unavailable.")
    return previous


async def latest(database, property_id, lock=False):
    head = await database.get(
        ListingPublication, property_id, with_for_update=lock, populate_existing=lock
    )
    return head, (await history(database, head) if head else None)


async def current_status(database, parent, timestamp=None):
    """Owner-visible state; safe to compute without the synthetic switch.

    An owner-published listing (SRS-A-003) is decided by its own requirements; the event
    is then None, because no administrator approved it.
    """
    timestamp = timestamp or now()
    head = await database.get(OwnerListing, parent.id)
    if head is not None:
        from app.services import owner_listing

        reasons = await owner_listing.reasons(database, parent, head, timestamp)
        if head.state == "removed":
            return "suspended", ["suspended"], None
        return ("not_published" if reasons else "published"), reasons, None
    try:
        _, event = await latest(database, parent.id)
    except HTTPException:
        return "not_published", ["decision_unavailable"], None
    if event is None:
        return "not_approved", ["not_approved"], None
    if event.action == "suspended":
        return "suspended", ["suspended"], event
    snapshot = {key: getattr(event, key) for key in SNAPSHOT}
    reasons = await eligibility(database, parent, snapshot, timestamp)
    return ("not_published" if reasons else "published"), reasons, event


async def owner_status(database, parent):
    timestamp = now()
    state, reasons, event = await current_status(database, parent, timestamp)
    if await database.get(OwnerListing, parent.id) is not None:
        # Owner-published listings explain themselves through /listing (SRS-A-003).
        reasons = ["suspended"] if state == "suspended" else []
    return PublicationStatus(
        property_id=parent.id,
        state=state,
        reasons=reasons,
        approved_at=event.created_at if event and event.action == "approved" else None,
        suspend_reason=event.suspend_reason if event else None,
        server_time=timestamp,
    )


async def candidate(database, actor, parent, settings):
    """The exact version this administrator could approve, with any blockers."""
    try:
        review = await findings.review(database, actor, parent.id, settings)
    except HTTPException as error:
        if error.status_code in {403, 404, 409}:
            return None, None, ["review"]
        raise
    record = await database.get(ListingReview, parent.id)
    offer = await database.get(RentalOffer, record.offer_id)
    items = {item.category: item for item in review.items}
    selected, _ = await photos(database, parent.id)
    snapshot = {
        "owner_id": parent.owner_id,
        "review_version": review.review_version,
        "context_digest": review.context_digest,
        "property_version": parent.version,
        "offer_id": offer.id,
        "offer_version": offer.version,
        "assignment_version": review.assignment_version,
        **{field: items[category].version for category, field in CHECKS.items()},
        "photo_digest": selected,
    }
    blockers = await eligibility(database, parent, snapshot, now())
    if "checks" not in blockers and any(
        item.effective_state != "accepted" for item in items.values()
    ):
        blockers.append("checks")
    return review, snapshot, blockers


async def administrator_view(database, actor, property_id, settings):
    await enabled(database, settings)
    parent = await database.get(Property, property_id)
    if parent is None or await database.get(ListingReview, property_id) is None:
        raise HTTPException(404, "Listing not found.")
    head, last = await latest(database, property_id)
    review, snapshot, blockers = await candidate(database, actor, parent, settings)
    timestamp = now()
    state, reasons, event = await current_status(database, parent, timestamp)
    return PublicationReview(
        property_id=property_id,
        state=state,
        reasons=reasons,
        approved_at=event.created_at if event and event.action == "approved" else None,
        suspend_reason=event.suspend_reason if event else None,
        server_time=timestamp,
        version=head.version if head else 0,
        review_version=review.review_version if review else None,
        context_digest=review.context_digest if review else None,
        approval_blockers=blockers,
        can_approve=review is not None and not blockers and state != "published",
        can_suspend=bool(last and last.action == "approved"),
    )


async def decide(database, actor, property_id, payload, settings):
    await enabled(database, settings)
    parent = await database.get(Property, property_id)
    if parent is None or await database.get(ListingReview, property_id) is None:
        raise HTTPException(404, "Listing not found.")
    snapshot = None
    if payload.decision == "approve":
        review, snapshot, blockers = await candidate(database, actor, parent, settings)
        if review is None:
            raise HTTPException(404, "Only the administrator who assigned the duty can approve.")
        if (payload.expected_review_version, payload.expected_context) != (
            review.review_version,
            review.context_digest,
        ):
            raise HTTPException(409, "The listing changed. Reload before deciding.")
        if blockers:
            raise HTTPException(409, "Publication prerequisites are not met. Reload the checklist.")
    head, last = await latest(database, property_id, lock=True)
    if payload.expected_version != (head.version if head else 0):
        raise HTTPException(409, "The publication decision changed. Reload before deciding.")
    if payload.decision == "suspend":
        if not (last and last.action == "approved"):
            raise HTTPException(409, "Only an approved listing can be suspended.")
        snapshot = {key: getattr(last, key) for key in SNAPSHOT}
    elif last and last.action == "approved" and not (await current_status(database, parent))[1]:
        raise HTTPException(409, "This listing is already published.")
    event = ListingPublicationEvent(
        property_id=property_id,
        version=head.version + 1 if head else 1,
        action="approved" if payload.decision == "approve" else "suspended",
        suspend_reason=payload.suspend_reason,
        actor_id=actor.user.id,
        created_at=now(),
        previous_digest=head.digest if head else None,
        **snapshot,
    )
    if event.version > 1000:
        raise HTTPException(409, "Publication history is full.")
    event.digest = digest(event)
    if head is None:
        database.add(ListingPublication(property_id=property_id, version=1, digest=event.digest))
        try:
            await database.flush()
        except IntegrityError as error:
            raise HTTPException(
                409, "The publication decision changed. Reload before deciding."
            ) from error
    else:
        head.version, head.digest = event.version, event.digest
        await database.flush()
    database.add(event)
    await database.flush()
    return await administrator_view(database, actor, property_id, settings)


async def suspend(database, actor_id, property_id, reason, settings):
    """Appends a suspension to an approved listing; used by report moderation (F27).

    An owner-published listing (SRS-A-003) is removed instead; that needs no synthetic
    switch, because it only hides a listing.
    """
    if await database.get(OwnerListing, property_id) is not None:
        from app.services import owner_listing

        await owner_listing.remove(database, actor_id, property_id, reason)
        return
    await enabled(database, settings)
    head, last = await latest(database, property_id, lock=True)
    if not (last and last.action == "approved"):
        raise HTTPException(409, "Only an approved listing can be suspended.")
    event = ListingPublicationEvent(
        property_id=property_id,
        version=head.version + 1,
        action="suspended",
        suspend_reason=reason,
        actor_id=actor_id,
        created_at=now(),
        previous_digest=head.digest,
        **{key: getattr(last, key) for key in SNAPSHOT},
    )
    if event.version > 1000:
        raise HTTPException(409, "Publication history is full.")
    event.digest = digest(event)
    head.version, head.digest = event.version, event.digest
    await database.flush()
    database.add(event)
    await database.flush()


async def recovery_findings(database):
    count = 0
    for head in (await database.scalars(select(ListingPublication))).all():
        try:
            await history(database, head)
        except HTTPException:
            count += 1
    return count
