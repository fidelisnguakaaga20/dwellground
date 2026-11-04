"""Public reads of published listings; eligibility is recomputed on every request."""

from fastapi import HTTPException
from sqlalchemy import select

from app.models.availability import RentalAvailability
from app.models.geography import GeographyNode, PropertyLocation
from app.models.listing_details import AMENITIES, ListingDetails
from app.models.media import MediaJob
from app.models.photo import PropertyPhoto
from app.models.property import Property
from app.models.publication import ListingPublication
from app.models.rental import RentalOffer
from app.models.verification_finding import VerificationFinding
from app.schemas.public_listing import (
    PublicCharge,
    PublicCheck,
    PublicListing,
    PublicListingPage,
    PublicListingSummary,
)
from app.services import publication
from app.services import verification_finding as findings
from app.services.rental import detail as rental_detail

PAGE_SIZE = 50
MAX_SCANNED = 500
NOT_FOUND = "Listing not found."
CHARGE_FIELDS = {
    "category",
    "amount_kobo",
    "mandatory",
    "refundability",
    "frequency",
    "due_before_move_in_kobo",
}


async def published(database, property_id, timestamp):
    """The property and its approval, or the same 404 for unknown and unpublished listings."""
    parent = await database.get(Property, property_id)
    if parent is None:
        raise HTTPException(404, NOT_FOUND)
    state, _, event = await publication.current_status(database, parent, timestamp)
    if state != "published":
        raise HTTPException(404, NOT_FOUND)
    return parent, event


async def neighbourhood(database, parent):
    """The neighbourhood label only; a locality is narrower and stays private."""
    location = await database.get(PropertyLocation, parent.id)
    node = (
        await database.get(GeographyNode, location.node_id)
        if location and location.node_id
        else None
    )
    if node is not None and node.kind == "locality":
        node = await database.get(GeographyNode, node.parent_id)
    if node is None or node.kind != "neighborhood":
        raise HTTPException(404, NOT_FOUND)
    return node.label


async def photo_ids(database, parent):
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


async def build(database, parent, event):
    offer = await database.get(RentalOffer, event.offer_id)
    terms = await rental_detail(database, offer)
    details = await database.get(ListingDetails, parent.id)
    declaration = await database.get(RentalAvailability, offer.id)
    checks = []
    for category in publication.CHECKS:
        head = await database.get(VerificationFinding, (parent.id, category))
        accepted = await findings.history(database, head)
        checks.append(
            PublicCheck(category=category, checked_month=accepted.created_at.strftime("%Y-%m"))
        )
    return PublicListing(
        id=parent.id,
        neighbourhood=await neighbourhood(database, parent),
        property_type=parent.property_type,
        bedrooms=parent.bedrooms,
        bathrooms=parent.bathrooms,
        furnishing=parent.furnishing,
        **{name: getattr(details, name) for name in AMENITIES},
        rent_amount_kobo=terms.rent_amount_kobo,
        rent_period=terms.rent_period,
        upfront_periods=terms.upfront_periods,
        available_from=terms.available_from,
        charges=[
            PublicCharge(**charge.model_dump(include=CHARGE_FIELDS)) for charge in terms.charges
        ],
        costs=terms.costs,
        photo_ids=await photo_ids(database, parent),
        checks=checks,
        availability_confirmed_on=declaration.declared_at.date(),
    )


async def detail(database, property_id):
    parent, event = await published(database, property_id, publication.now())
    return await build(database, parent, event)


async def listing_page(database, page):
    """Published listings, newest approval first. A simple stand-in until F23 search."""
    timestamp = publication.now()
    heads = (
        await database.scalars(
            select(ListingPublication).order_by(ListingPublication.property_id).limit(MAX_SCANNED)
        )
    ).all()
    found = []
    for head in heads:
        parent = await database.get(Property, head.property_id)
        state, _, event = await publication.current_status(database, parent, timestamp)
        if state == "published":
            found.append((event, parent))
    found.sort(key=lambda pair: (pair[0].created_at, pair[1].id), reverse=True)
    start = (page - 1) * PAGE_SIZE
    items = []
    for event, parent in found[start : start + PAGE_SIZE]:
        listing = await build(database, parent, event)
        items.append(
            PublicListingSummary(
                id=listing.id,
                neighbourhood=listing.neighbourhood,
                property_type=listing.property_type,
                bedrooms=listing.bedrooms,
                rent_amount_kobo=listing.rent_amount_kobo,
                rent_period=listing.rent_period,
                total_mandatory_move_in_kobo=listing.costs.total_mandatory_move_in_kobo,
                photo_id=listing.photo_ids[0] if listing.photo_ids else None,
            )
        )
    return PublicListingPage(items=items, page=page, has_more=len(found) > start + PAGE_SIZE)


async def photo(database, property_id, photo_id):
    """The job for an approved photograph of a currently published listing."""
    parent, _ = await published(database, property_id, publication.now())
    if photo_id not in await photo_ids(database, parent):
        raise HTTPException(404, "Photo not found.")
    return await database.get(MediaJob, photo_id)
