"""Owner-published listings (SRS-A-003, decision 204): list, unlist and see why not public."""

import uuid

from fastapi import APIRouter, Request

from app.schemas.owner_listing import (
    OwnerListingPublish,
    OwnerListingStatus,
    OwnerListingUnpublish,
)
from app.services import owner_listing
from app.services.auth import lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import owned, write_limits

router = APIRouter(prefix="/landlord/properties", tags=["owner listings"])


@router.get("/{property_id}/listing", response_model=OwnerListingStatus)
async def read(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        return await owner_listing.status(database, parent)


@router.post("/{property_id}/listing/publish", response_model=OwnerListingStatus)
async def publish(property_id: uuid.UUID, payload: OwnerListingPublish, request: Request):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        return await owner_listing.publish(
            database, context.user, parent, payload.expected_version, payload.confirmed
        )


@router.post("/{property_id}/listing/unpublish", response_model=OwnerListingStatus)
async def unpublish(property_id: uuid.UUID, payload: OwnerListingUnpublish, request: Request):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        return await owner_listing.unpublish(
            database, context.user, parent, payload.expected_version
        )
