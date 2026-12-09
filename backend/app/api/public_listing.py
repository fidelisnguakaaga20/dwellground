"""Anonymous search and reads of currently published listings; tenants' saved listings."""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.schemas.public_listing import (
    AreaRentalList,
    PublicListing,
    PublicListingPage,
    SavedListingList,
    SearchFilters,
)
from app.services import public_index as index
from app.services import public_listing as listings
from app.services.auth import (
    enforce_limits,
    lookup_session,
    require_csrf,
    session_factory,
    source_address,
)
from app.services.media import read_derivative
from app.services.mfa import require_permission

router = APIRouter(prefix="/listings", tags=["public listings"])
SAVE = "listings:save"


async def public_quota(request):
    await enforce_limits(
        session_factory(request),
        [
            (
                "listing-read-ip",
                source_address(request),
                request.app.state.settings.listing_public_read_ip_limit,
                60,
            )
        ],
    )


@router.get("", response_model=PublicListingPage)
async def public_listings(
    request: Request,
    filters: Annotated[SearchFilters, Query()],
    page: int = Query(1, ge=1, le=10),
):
    await public_quota(request)
    # Re-check a few changed listings first so a change shows at once (decision 177).
    await index.catch_up(session_factory(request), index.SEARCH_CATCH_UP)
    async with session_factory(request)() as database, database.begin():
        return await listings.search(database, filters, page)


@router.get("/areas", response_model=AreaRentalList)
async def area_rentals(request: Request):
    """House counts per approved area for the Areas page (decision 222)."""
    await public_quota(request)
    await index.catch_up(session_factory(request), index.SEARCH_CATCH_UP)
    async with session_factory(request)() as database, database.begin():
        return await listings.area_rentals(database)


async def save_quota(request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), SAVE)
        user_id = context.user.id
    await enforce_limits(
        session_factory(request),
        [
            (
                "saved-listing-write",
                str(user_id),
                request.app.state.settings.saved_listing_write_limit,
                900,
            )
        ],
    )


@router.get("/saved", response_model=SavedListingList)
async def saved_listings(request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), SAVE)
        saved = await listings.saved_ids(database, context.user)
    await index.catch_up(session_factory(request), index.SAVED_CATCH_UP, property_ids=saved)
    async with session_factory(request)() as database, database.begin():
        return await listings.saved(database, context.user)


@router.put("/{property_id}/saved", status_code=204)
async def save_listing(property_id: uuid.UUID, request: Request):
    await save_quota(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), SAVE)
        await listings.save(database, context.user, property_id)
    return Response(status_code=204)


@router.delete("/{property_id}/saved", status_code=204)
async def remove_saved_listing(property_id: uuid.UUID, request: Request):
    await save_quota(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), SAVE)
        await listings.unsave(database, context.user, property_id)
    return Response(status_code=204)


@router.get("/{property_id}", response_model=PublicListing)
async def public_listing(property_id: uuid.UUID, request: Request):
    await public_quota(request)
    await index.catch_up(session_factory(request), 1, property_ids=[property_id], wait=True)
    async with session_factory(request)() as database, database.begin():
        return await listings.detail(database, property_id)


@router.get(
    "/{property_id}/photos/{photo_id}",
    response_class=Response,
    responses={
        200: {"content": {"image/webp": {"schema": {"type": "string", "format": "binary"}}}}
    },
)
async def public_photo(property_id: uuid.UUID, photo_id: uuid.UUID, request: Request):
    await public_quota(request)
    await index.catch_up(session_factory(request), 1, property_ids=[property_id], wait=True)
    async with session_factory(request)() as database, database.begin():
        job = await listings.photo(database, property_id, photo_id)
        content = await read_derivative(request.app.state.settings, job)
    if content is None:
        raise HTTPException(503, "The photo is temporarily unavailable.")
    return Response(
        content,
        media_type="image/webp",
        headers={
            "Content-Disposition": 'inline; filename="listing-photo.webp"',
            "Cross-Origin-Resource-Policy": "same-origin",
            "Referrer-Policy": "no-referrer",
        },
    )
