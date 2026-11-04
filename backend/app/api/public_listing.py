"""Anonymous reads of currently published listings only."""

import uuid

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.schemas.public_listing import PublicListing, PublicListingPage
from app.services import public_listing as listings
from app.services.auth import enforce_limits, session_factory, source_address
from app.services.media import read_derivative

router = APIRouter(prefix="/listings", tags=["public listings"])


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
async def public_listings(request: Request, page: int = Query(1, ge=1, le=10)):
    await public_quota(request)
    async with session_factory(request)() as database, database.begin():
        return await listings.listing_page(database, page)


@router.get("/{property_id}", response_model=PublicListing)
async def public_listing(property_id: uuid.UUID, request: Request):
    await public_quota(request)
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
