"""Keeping the checked public listing index current (F31, decision 177).

Database triggers mark a listing whenever data that feeds its publication check or its
public text changes; reads hide marked listings. This module re-runs the full check for
marked listings and for rows that have not been checked for a while, then writes or
removes the row and clears only the marks it saw. If it stops, listings only disappear:
nothing that failed a check can appear.

A re-check holds a per-listing advisory lock for its transaction, so two re-checks of one
listing never interleave and a later one always writes last. It reads the marks before
the data, so a change committed after that read keeps its mark and the listing stays
hidden until the next re-check.
"""

import asyncio
import logging

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.models.geography import GeographyNode, PropertyLocation
from app.models.owner_listing import OwnerListing
from app.models.property import Property
from app.models.public_index import PublicListingChange, PublicListingRow
from app.services import owner_listing, public_listing, publication

logger = logging.getLogger("dwellground.public_index")
# Advisory lock namespace for listing re-checks (any fixed 32-bit number unused elsewhere).
LOCK_NAMESPACE = 177_031
BATCH = 50
SWEEP_BATCH = 20
# Reads re-check at most this many due listings first, so they never wait long.
SEARCH_CATCH_UP = 5
SAVED_CATCH_UP = 20


async def checked(database, property_id, timestamp):
    """Row values for a listing that passes the full check apart from pilot coverage."""
    parent = await database.get(Property, property_id)
    if parent is None:
        return None
    head = await database.get(OwnerListing, property_id)
    try:
        if head is not None:
            # Owner-published (SRS-A-003): its own requirements, no approval event.
            reasons = await owner_listing.reasons(database, parent, head, timestamp)
            event = None
        else:
            _, reasons, event = await publication.current_status(database, parent, timestamp)
    except HTTPException:
        return None
    # Coverage is applied live by every read, so a pilot change needs no re-check.
    if not set(reasons) <= {"coverage"} or (
        head is None and (event is None or event.action != "approved")
    ):
        return None
    location = await database.get(PropertyLocation, parent.id)
    node = (
        await database.get(GeographyNode, location.node_id)
        if location and location.node_id
        else None
    )
    if node is None:
        return None
    try:
        listing, deadline = (
            await public_listing.assemble_owner(database, parent)
            if head is not None
            else await public_listing.assemble(database, parent, event)
        )
    except HTTPException, ValidationError:
        return None
    return {
        "publication_version": head.version if head is not None else event.version,
        "location_node_id": node.id,
        "location_kind": node.kind,
        "location_parent_id": node.parent_id,
        "property_type": listing.property_type,
        "bedrooms": listing.bedrooms,
        "furnishing": listing.furnishing,
        "annual_rent_kobo": listing.costs.annual_equivalent_rent_kobo,
        "move_in_kobo": listing.costs.total_mandatory_move_in_kobo,
        "available_from": listing.available_from,
        "approved_at": head.listed_at if head is not None else event.created_at,
        "listing": listing.model_dump(mode="json"),
        "valid_until": deadline,
    }


async def refresh(factory, property_id, wait=False):
    """Check one listing again; False when another re-check of it is running."""
    async with factory() as database, database.begin():
        key = func.hashtext(str(property_id))
        if wait:
            await database.execute(select(func.pg_advisory_xact_lock(LOCK_NAMESPACE, key)))
        elif not await database.scalar(select(func.pg_try_advisory_xact_lock(LOCK_NAMESPACE, key))):
            return False
        marks = list(
            (
                await database.scalars(
                    select(PublicListingChange.id).where(
                        PublicListingChange.property_id == property_id
                    )
                )
            ).all()
        )
        timestamp = publication.now()
        values = await checked(database, property_id, timestamp)
        if values is None:
            await database.execute(
                delete(PublicListingRow).where(PublicListingRow.property_id == property_id)
            )
        else:
            values["checked_at"] = timestamp
            statement = insert(PublicListingRow).values(property_id=property_id, **values)
            await database.execute(
                statement.on_conflict_do_update(
                    index_elements=[PublicListingRow.property_id],
                    set_={name: statement.excluded[name] for name in values},
                )
            )
        if marks:
            await database.execute(
                delete(PublicListingChange).where(PublicListingChange.id.in_(marks))
            )
    return True


async def due(factory, limit, property_ids, older_than):
    """Marked listings (oldest mark first), then rows checked before ``older_than``."""
    async with factory() as database, database.begin():
        marked = select(PublicListingChange.property_id)
        if property_ids is not None:
            marked = marked.where(PublicListingChange.property_id.in_(property_ids))
        found = list(
            (
                await database.scalars(
                    marked.group_by(PublicListingChange.property_id)
                    .order_by(func.min(PublicListingChange.id))
                    .limit(limit)
                )
            ).all()
        )
        if len(found) < limit:
            aged = select(PublicListingRow.property_id).where(
                PublicListingRow.checked_at < older_than
            )
            if property_ids is not None:
                aged = aged.where(PublicListingRow.property_id.in_(property_ids))
            if found:
                aged = aged.where(PublicListingRow.property_id.not_in(found))
            found += (
                await database.scalars(
                    aged.order_by(PublicListingRow.checked_at).limit(limit - len(found))
                )
            ).all()
    return found


async def recheck(factory, property_ids, wait=False):
    done = 0
    for property_id in property_ids:
        try:
            done += await refresh(factory, property_id, wait=wait)
        except Exception as error:  # noqa: BLE001 - one bad listing stays hidden, others go on
            logger.warning(
                "public_listing_check_failed", extra={"error_type": type(error).__name__}
            )
    return done


async def catch_up(factory, limit, property_ids=None, wait=False):
    """Re-check up to ``limit`` marked listings, or rows already hidden for age.

    Reads call this first, so a change is reflected at once. Returns how many listings
    were re-checked.
    """
    older_than = publication.now() - public_listing.MAX_AGE
    return await recheck(factory, await due(factory, limit, property_ids, older_than), wait)


async def sweep(factory, limit):
    """Re-check the rows checked longest ago, before they reach ``MAX_AGE``."""
    older_than = publication.now() - public_listing.SWEEP_AGE
    async with factory() as database, database.begin():
        stale = (
            await database.scalars(
                select(PublicListingRow.property_id)
                .where(PublicListingRow.checked_at < older_than)
                .order_by(PublicListingRow.checked_at)
                .limit(limit)
            )
        ).all()
    return await recheck(factory, stale)


async def maintain(factory, interval):
    """Background re-checking inside the API process until cancelled."""
    while True:
        try:
            while await catch_up(factory, BATCH) == BATCH:
                pass
            await sweep(factory, SWEEP_BATCH)
        except Exception as error:  # noqa: BLE001 - keep re-checking after a database error
            logger.warning(
                "public_listing_index_failed", extra={"error_type": type(error).__name__}
            )
        await asyncio.sleep(interval)
