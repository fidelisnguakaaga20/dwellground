"""Public search and reads of published listings, and tenants' saved listings.

Search, listing pages, photographs and saved lists read the checked public listing
index (decision 177): a row is the result of the full publication check, hidden at once
when any of its data changes (a database trigger marks it), when a deadline passes or
when it has not been checked for ``MAX_AGE``. Pilot coverage is applied live on every
read. Saving, contact, enquiries and viewings still run the full check every time.
"""

import unicodedata
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, case, delete, exists, false, func, or_, select

from app.models.auth import User
from app.models.availability import RentalAvailability
from app.models.geography import GeographyNode, PropertyLocation
from app.models.listing_details import AMENITIES, ListingDetails
from app.models.media import MediaJob
from app.models.photo import PropertyPhoto
from app.models.property import Property
from app.models.public_index import PublicListingChange, PublicListingRow
from app.models.rental import RentalOffer
from app.models.saved_listing import SavedListing
from app.models.verification_finding import VerificationFinding
from app.schemas.public_listing import (
    AreaRentalList,
    AreaRentals,
    PublicCharge,
    PublicCheck,
    PublicListing,
    PublicListingPage,
    PublicListingSummary,
    SavedListingItem,
    SavedListingList,
    SearchFilters,
)
from app.services import area_observation as areas
from app.services import pilot, publication, street_facts
from app.services import verification_finding as findings
from app.services.rental import detail as rental_detail

PAGE_SIZE = 50
MAX_SAVED = 200
# A row not checked again within MAX_AGE is hidden until it is. The API re-checks rows
# older than SWEEP_AGE, so this happens only if re-checking stops or falls behind.
MAX_AGE = timedelta(hours=3)
SWEEP_AGE = timedelta(hours=1)
NOT_FOUND = "Listing not found."


def utc_now():
    return datetime.now(UTC)


CHARGE_FIELDS = {
    "category",
    "amount_kobo",
    "mandatory",
    "refundability",
    "frequency",
    "due_before_move_in_kobo",
}


async def published(database, property_id, timestamp):
    """The property and its approval, or the same 404 for unknown and unpublished listings.

    The full check, for actions that must see the current state (SRS 40).
    """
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


async def assemble(database, parent, event):
    """The public listing for an approved event, and the time it stops being valid.

    The deadline is the earliest of the availability confirmation's expiry and each
    accepted check's expiry; the pilot decision's end is applied live by reads.
    """
    offer = await database.get(RentalOffer, event.offer_id)
    deadlines = []
    checks = []
    for category in publication.CHECKS:
        head = await database.get(VerificationFinding, (parent.id, category))
        accepted = await findings.history(database, head)
        deadlines.append(accepted.expires_at)
        checks.append(
            PublicCheck(category=category, checked_month=accepted.created_at.strftime("%Y-%m"))
        )
    return await build(database, parent, offer, checks, deadlines)


async def assemble_owner(database, parent):
    """The public listing for an owner-published house (SRS-A-003): no checks to show."""
    from app.services import owner_listing

    offer = await owner_listing.offer_of(database, parent)
    if offer is None:
        raise HTTPException(404, NOT_FOUND)
    return await build(database, parent, offer, [], [])


async def build(database, parent, offer, checks, deadlines):
    from app.services.enquiry import contact_options

    terms = await rental_detail(database, offer)
    details = await database.get(ListingDetails, parent.id)
    declaration = await database.get(RentalAvailability, offer.id)
    if declaration is None or declaration.expires_at is None:
        raise HTTPException(404, NOT_FOUND)
    deadlines = [declaration.expires_at, *deadlines]
    street, street_agreed = await street_facts.public_view(database, parent.id)
    listing = PublicListing(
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
        contact_options=await contact_options(database, parent),
        viewing_address_shared=details.share_viewing_address is True,
        description=public_text(parent.description),
        area_description=public_text(parent.area_description),
        street=street,
        street_agreed=street_agreed,
    )
    return listing, min(deadlines)


def public_text(value: str | None) -> str | None:
    """Owner text renters may read: normalized, and None if it holds contact details."""
    from app.services.area_observation import CONTACT

    if not value:
        return None
    lines = [
        " ".join(
            "".join(
                character
                for character in line
                if unicodedata.category(character) not in {"Cc", "Cf"}
            ).split()
        )
        for line in unicodedata.normalize("NFKC", value).splitlines()
    ]
    text = "\n".join(line for line in lines if line).strip()
    if not text or CONTACT.search(text):
        return None
    return text


def visible(timestamp):
    """Index rows unchanged since their check, unexpired and checked recently."""
    return and_(
        PublicListingRow.valid_until > timestamp,
        PublicListingRow.checked_at > timestamp - MAX_AGE,
        ~exists().where(PublicListingChange.property_id == PublicListingRow.property_id),
    )


async def covered(database):
    """Coverage by the current pilot decision, read live on every request."""
    record = await pilot.current(database)
    return coverage_clause(pilot.values(record) if record else None, pilot.utc_now())


def coverage_clause(decision, now):
    """``pilot.coverage_reason(...) == "supported"`` as SQL over index rows."""
    if pilot.effective(decision, now) != "approved":
        return false()
    areas_ = list(decision.neighborhood_ids)
    place = and_(
        PublicListingRow.location_kind == "neighborhood",
        PublicListingRow.location_node_id.in_(areas_),
    )
    if decision.include_localities:
        place = or_(
            place,
            and_(
                PublicListingRow.location_kind == "locality",
                PublicListingRow.location_parent_id.in_(areas_),
            ),
        )
    return and_(place, PublicListingRow.property_type.in_(list(decision.property_types)))


async def shown(database, property_id):
    """The public listing from the index, or the same 404 for unknown and hidden ones."""
    listing = await database.scalar(
        select(PublicListingRow.listing).where(
            PublicListingRow.property_id == property_id,
            visible(publication.now()),
            await covered(database),
        )
    )
    if listing is None:
        raise HTTPException(404, NOT_FOUND)
    return PublicListing.model_validate(listing)


async def detail(database, property_id):
    from app.services.enquiry import replies_quickly

    listing = await shown(database, property_id)
    parent = await database.get(Property, property_id)
    listing.owner_replies_quickly = parent is not None and await replies_quickly(
        database, parent.owner_id
    )
    return listing


def summary(listing, saved_at=None):
    return PublicListingSummary(
        id=listing.id,
        neighbourhood=listing.neighbourhood,
        property_type=listing.property_type,
        bedrooms=listing.bedrooms,
        furnishing=listing.furnishing,
        rent_amount_kobo=listing.rent_amount_kobo,
        rent_period=listing.rent_period,
        annual_equivalent_rent_kobo=listing.costs.annual_equivalent_rent_kobo,
        total_mandatory_move_in_kobo=listing.costs.total_mandatory_move_in_kobo,
        available_from=listing.available_from,
        availability_confirmed_on=listing.availability_confirmed_on,
        checks=listing.checks,
        photo_id=listing.photo_ids[0] if listing.photo_ids else None,
        bathrooms=listing.bathrooms,
        water_supply=listing.water_supply,
        electricity_connection=listing.electricity_connection,
        photo_count=len(listing.photo_ids),
    )


async def search(database, filters: SearchFilters, page):
    """Published listings matching the filters, read from the checked index."""
    timestamp = publication.now()
    if filters.area is not None:
        decision = await areas.public_decision(database)
        if decision is None or filters.area not in decision.neighborhood_ids:
            # Never substitute another area for one outside the approved pilot.
            return PublicListingPage(
                items=[], page=page, has_more=False, complete=True, area_supported=False
            )
    row = PublicListingRow
    query = select(row.listing).where(visible(timestamp), await covered(database))
    if filters.area is not None:
        query = query.where(
            or_(row.location_node_id == filters.area, row.location_parent_id == filters.area)
        )
    if filters.property_type is not None:
        query = query.where(row.property_type == filters.property_type)
    if filters.min_bedrooms is not None:
        query = query.where(row.bedrooms >= filters.min_bedrooms)
    if filters.furnishing is not None:
        query = query.where(row.furnishing == filters.furnishing)
    # A missing figure never matches a budget: SQL comparisons with NULL are not true.
    if filters.max_annual_rent is not None:
        query = query.where(row.annual_rent_kobo <= filters.max_annual_rent * 100)
    if filters.max_move_in is not None:
        query = query.where(row.move_in_kobo <= filters.max_move_in * 100)
    if filters.available_by is not None:
        query = query.where(row.available_from <= filters.available_by)
    if filters.sort == "move_in":
        query = query.order_by(row.move_in_kobo.asc().nulls_last(), row.property_id)
    else:
        query = query.order_by(row.approved_at.desc(), row.property_id.desc())
    start = (page - 1) * PAGE_SIZE
    listings = (await database.scalars(query.offset(start).limit(PAGE_SIZE + 1))).all()
    return PublicListingPage(
        items=[summary(PublicListing.model_validate(item)) for item in listings[:PAGE_SIZE]],
        page=page,
        has_more=len(listings) > PAGE_SIZE,
        complete=True,
        area_supported=True,
    )


AREA_FIELDS = (
    "houses",
    "lowest_annual_rent_kobo",
    "water_present",
    "electricity_present",
    "road_answered",
    "road_tarred",
    "water_source_answered",
    "borehole",
    "flooding_answered",
    "flooding_seen",
)


async def area_rentals(database):
    """Per approved area: public houses, lowest yearly rent and owners' water/electricity
    answers (decision 222). Reads the same checked index and coverage as search."""
    decision = await areas.public_decision(database)
    if decision is None:
        return AreaRentalList(items=[])
    row = PublicListingRow
    area = case(
        (row.location_kind == "neighborhood", row.location_node_id), else_=row.location_parent_id
    )
    said = row.listing["water_supply"].astext == "present"
    power = row.listing["electricity_connection"].astext == "present"
    road = row.listing["street"]["road"].astext
    water = row.listing["street"]["water_source"].astext
    flooding = row.listing["street"]["street_flooding"].astext
    query = (
        select(
            area.label("area"),
            func.count(),
            func.min(row.annual_rent_kobo),
            func.count().filter(said),
            func.count().filter(power),
            func.count(road),
            func.count().filter(road.in_(("tarred_good", "tarred_bad"))),
            func.count(water),
            func.count().filter(water == "borehole"),
            func.count(flooding),
            func.count().filter(flooding.in_(("often", "sometimes"))),
        )
        .where(visible(publication.now()), await covered(database))
        .group_by(area)
    )
    counts = {item[0]: tuple(item[1:]) for item in (await database.execute(query)).all()}
    items = []
    for node in decision.neighborhood_ids:
        found = counts.get(node, (0, None, *[0] * 8))
        items.append(AreaRentals(area_id=node, **dict(zip(AREA_FIELDS, found, strict=True))))
    return AreaRentalList(items=items)


async def save(database, user, property_id):
    """Save a currently published listing; unpublished ones get the same 404 as unknown ones."""
    await published(database, property_id, publication.now())
    # Locking the account row serializes concurrent saves against the per-account cap.
    await database.get(User, user.id, with_for_update=True)
    if await database.get(SavedListing, (user.id, property_id)) is not None:
        return
    count = await database.scalar(
        select(func.count()).select_from(SavedListing).where(SavedListing.user_id == user.id)
    )
    if count >= MAX_SAVED:
        raise HTTPException(409, f"You can save up to {MAX_SAVED} listings. Remove some first.")
    database.add(SavedListing(user_id=user.id, property_id=property_id, created_at=utc_now()))


async def unsave(database, user, property_id):
    await database.execute(
        delete(SavedListing).where(
            SavedListing.user_id == user.id, SavedListing.property_id == property_id
        )
    )


async def saved_ids(database, user):
    return list(
        (
            await database.scalars(
                select(SavedListing.property_id).where(SavedListing.user_id == user.id)
            )
        ).all()
    )


async def saved(database, user):
    """Saved listings; ones not shown publicly now say only that they are unavailable."""
    rows = (
        await database.scalars(
            select(SavedListing)
            .where(SavedListing.user_id == user.id)
            .order_by(SavedListing.created_at.desc(), SavedListing.property_id)
        )
    ).all()
    found = dict(
        (
            await database.execute(
                select(PublicListingRow.property_id, PublicListingRow.listing).where(
                    PublicListingRow.property_id.in_([row.property_id for row in rows]),
                    visible(publication.now()),
                    await covered(database),
                )
            )
        ).all()
    )
    items = [
        SavedListingItem(
            property_id=row.property_id,
            saved_at=row.created_at,
            listing=(
                summary(PublicListing.model_validate(found[row.property_id]))
                if row.property_id in found
                else None
            ),
        )
        for row in rows
    ]
    return SavedListingList(items=items, limit=MAX_SAVED)


async def photo(database, property_id, photo_id):
    """The job for an approved photograph of a listing shown publicly now."""
    listing = await shown(database, property_id)
    if photo_id not in listing.photo_ids:
        raise HTTPException(404, "Photo not found.")
    job = await database.get(MediaJob, photo_id)
    if job is None or job.status != "ready":
        raise HTTPException(404, "Photo not found.")
    return job
