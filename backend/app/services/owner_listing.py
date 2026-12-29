"""Owner-published listings (SRS-A-003, decision 204).

An owner lists their own house after confirming it is theirs, or theirs to let, and that
fake listings are removed. No document, visit or administrator approval is needed. The
listing is public only while every requirement below still holds, recomputed on every
check, and is hidden while several people have open reports about it. Staff can remove
it, after which the owner cannot list it again. Public pages say it is not checked.
"""

from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import distinct, func, select

from app.models.auth import User
from app.models.availability import RentalAvailability
from app.models.geography import GeographyNode, PropertyLocation
from app.models.listing_details import ListingDetails
from app.models.media import MediaJob
from app.models.owner_listing import DECLARATION, OwnerListing, OwnerListingEvent
from app.models.photo import PropertyPhoto
from app.models.rental import RentalOffer
from app.models.report import UserReport
from app.schemas.owner_listing import OwnerListingStatus
from app.services import phone_rule, pilot, saved_updates
from app.services.availability import detail as availability_detail
from app.services.listing_details import issues as details_issues
from app.services.rental import detail as rental_detail
from app.services.review import check, property_issues

# Open reports from this many different people hide a listing until staff look at it.
REPORT_LIMIT = 3
DECLARATION_TEXT = (
    "I confirm this is my house, or I am allowed to rent it out, and that the details are "
    "true. I understand that fake listings are removed and the account is banned."
)
COVERAGE_TEXT = {
    "area_unknown": "Choose the area of the house.",
    "outside_coverage": "DWELLGROUND is not open in this area yet.",
    "unsupported_type": "DWELLGROUND does not list this type of house yet.",
}


def now():
    return datetime.now(UTC)


async def offer_of(database, parent):
    """The property's current rental offer, read without locking."""
    if parent.state != "draft":
        return None
    return await database.scalar(
        select(RentalOffer)
        .where(RentalOffer.property_id == parent.id, RentalOffer.state == "draft")
        .order_by(RentalOffer.created_at.desc(), RentalOffer.id)
        .limit(1)
    )


async def ready_photos(database, parent):
    return list(
        (
            await database.scalars(
                select(PropertyPhoto.id)
                .join(MediaJob, MediaJob.photo_id == PropertyPhoto.id)
                .where(
                    PropertyPhoto.property_id == parent.id,
                    PropertyPhoto.state == "quarantined",
                    MediaJob.status == "ready",
                )
                .order_by(PropertyPhoto.id)
            )
        ).all()
    )


async def reported(database, property_id):
    """Whether enough different people have open reports about this listing."""
    count = await database.scalar(
        select(func.count(distinct(UserReport.reporter_id))).where(
            UserReport.property_id == property_id,
            UserReport.subject == "listing",
            UserReport.state.in_(("open", "reviewing")),
        )
    )
    return count >= REPORT_LIMIT


async def requirements(database, parent, timestamp):
    """What the owner must finish before the house can be listed, as checklist items."""
    owner = await database.get(User, parent.owner_id)
    offer = await offer_of(database, parent)
    terms = await rental_detail(database, offer) if offer is not None else None
    declaration = await database.get(RentalAvailability, offer.id) if offer is not None else None
    location = await database.get(PropertyLocation, parent.id)
    node = (
        await database.get(GeographyNode, location.node_id)
        if location and location.node_id
        else None
    )
    coverage = await pilot.coverage(database, parent, location, await pilot.current(database))
    photos = await ready_photos(database, parent)
    details = await database.get(ListingDetails, parent.id)
    available = availability_detail(parent, offer, declaration, timestamp).fresh
    cost_issues = (
        ["Save the rent and move-in costs."]
        if terms is None
        else [
            *(["Save the date the house is free from."] if terms.available_from is None else []),
            *terms.costs.issues,
        ]
    )
    return [
        check(
            "account",
            "Active account with a confirmed email",
            []
            if owner and owner.status == "active" and owner.email_verified_at
            else ["Confirm your email address."],
        ),
        # Decision 214: only while real texts can be sent; otherwise the item is not shown.
        *(
            [
                check(
                    "phone",
                    "Confirmed phone number",
                    [] if owner and owner.phone_verified_at else ["Confirm your phone number."],
                )
            ]
            if phone_rule.required()
            else []
        ),
        check("property_details", "House details and private address", property_issues(parent)),
        check(
            "area",
            "Area of the house",
            []
            if node is not None and node.kind in {"neighborhood", "locality"}
            else [COVERAGE_TEXT["area_unknown"]],
        ),
        check(
            "coverage",
            "DWELLGROUND is open in this area",
            []
            if coverage.supported or node is None
            else [COVERAGE_TEXT.get(coverage.reason, "Listing is not open yet.")],
        ),
        check("costs", "Rent and move-in costs", cost_issues),
        check("amenities", "Amenities and sharing choices", details_issues(details)),
        check(
            "photos",
            "At least one photo",
            []
            if photos
            else ["Add at least one photo. A photo shows once its virus check finishes."],
        ),
        check(
            "availability",
            "Still available, confirmed in the last 7 days",
            [] if available else ["Confirm that the house is still available."],
        ),
    ]


async def reasons(database, parent, head, timestamp):
    """Why a listed house is not public now; empty means it is public."""
    if head.state == "removed":
        return ["removed"]
    if head.state != "listed":
        return ["not_listed"]
    found = [] if head.owner_id == parent.owner_id else ["owner"]
    items = await requirements(database, parent, timestamp)
    found += [item.key for item in items if item.status != "complete"]
    if await reported(database, parent.id):
        found.append("reports")
    return found


async def status(database, parent, head=None, timestamp=None):
    timestamp = timestamp or now()
    head = head or await database.get(OwnerListing, parent.id)
    items = await requirements(database, parent, timestamp)
    ready = all(item.status == "complete" for item in items)
    found = await reasons(database, parent, head, timestamp) if head else ["not_listed"]
    state = head.state if head else "not_listed"
    return OwnerListingStatus(
        property_id=parent.id,
        version=head.version if head else 0,
        state=state,
        published=not found,
        reasons=found,
        checks=items,
        can_publish=ready and state in {"not_listed", "unlisted"},
        can_unpublish=state == "listed",
        declaration=DECLARATION_TEXT,
        listed_at=head.listed_at if head else None,
        removed_reason=head.removed_reason if head else None,
        server_time=timestamp,
    )


def record(database, head, action, actor_id, moment, declaration=None, reason=None):
    database.add(
        OwnerListingEvent(
            property_id=head.property_id,
            version=head.version,
            action=action,
            actor_id=actor_id,
            declaration=declaration,
            reason=reason,
            created_at=moment,
        )
    )


async def publish(database, user, parent, expected_version, confirmed):
    """List the house now; refused unless every requirement holds and the owner confirmed."""
    if not confirmed:
        raise HTTPException(422, "Confirm that this is your house or that you may rent it out.")
    head = await database.get(OwnerListing, parent.id, with_for_update=True)
    if head is not None and head.state == "removed":
        raise HTTPException(409, "DWELLGROUND removed this listing. Contact support.")
    if expected_version != (head.version if head else 0):
        raise HTTPException(409, "This listing changed. Reload before continuing.")
    if head is not None and head.state == "listed":
        raise HTTPException(409, "This house is already listed.")
    moment = now()
    items = await requirements(database, parent, moment)
    if any(item.status != "complete" for item in items):
        raise HTTPException(409, "Finish the missing items first, then list the house.")
    if head is None:
        head = OwnerListing(
            property_id=parent.id,
            owner_id=user.id,
            state="listed",
            version=1,
            listed_at=moment,
            updated_at=moment,
        )
        database.add(head)
    else:
        if head.version >= 1000:
            raise HTTPException(409, "This listing has changed too often. Contact support.")
        head.state, head.version = "listed", head.version + 1
        head.listed_at = head.updated_at = moment
    await database.flush()
    record(database, head, "listed", user.id, moment, declaration=DECLARATION)
    await database.flush()
    return await status(database, parent, head, moment)


async def unpublish(database, user, parent, expected_version):
    head = await database.get(OwnerListing, parent.id, with_for_update=True)
    if head is None or head.version != expected_version:
        raise HTTPException(409, "This listing changed. Reload before continuing.")
    if head.state != "listed":
        raise HTTPException(409, "This house is not listed.")
    if head.version >= 1000:
        raise HTTPException(409, "This listing has changed too often. Contact support.")
    moment = now()
    head.state, head.version, head.updated_at = "unlisted", head.version + 1, moment
    await database.flush()
    record(database, head, "unlisted", user.id, moment)
    await database.flush()
    await saved_updates.tell_savers(database, parent.id, parent.owner_id, "saved_gone")
    return await status(database, parent, head, moment)


async def remove(database, actor_id, property_id, reason):
    """Staff removal; the owner can no longer list this house."""
    head = await database.get(OwnerListing, property_id, with_for_update=True)
    if head is None or head.state == "removed":
        raise HTTPException(409, "Only a listed or unlisted house can be removed.")
    if head.version >= 1000:
        raise HTTPException(409, "This listing has changed too often.")
    moment = now()
    head.state, head.removed_reason = "removed", reason
    head.version, head.updated_at = head.version + 1, moment
    await database.flush()
    record(database, head, "removed", actor_id, moment, reason=reason)
    await database.flush()


async def restore(database, actor_id, property_id):
    """Undo a removal made while a report was reviewed, once staff found no breach."""
    head = await database.get(OwnerListing, property_id, with_for_update=True)
    if head is None or head.state != "removed" or head.removed_reason != "report_under_review":
        return False
    if head.version >= 1000:
        return False
    moment = now()
    head.state, head.removed_reason = "listed", None
    head.version, head.updated_at = head.version + 1, moment
    await database.flush()
    record(database, head, "restored", actor_id, moment)
    await database.flush()
    return True
