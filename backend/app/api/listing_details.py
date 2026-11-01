"""Private owner settings only: these routes never disclose a contact or address."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request

from app.models.listing_details import ListingDetails
from app.schemas.listing_details import DetailsDetail, DetailsFields, DetailsSave
from app.services import listing_details
from app.services.auth import lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import event, owned, write_limits

router = APIRouter(prefix="/landlord/properties", tags=["private amenities and sharing choices"])


@router.get("/{property_id}/details", response_model=DetailsDetail)
async def read_details(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        record = await database.get(ListingDetails, parent.id, with_for_update=True)
        return listing_details.detail(parent, record)


@router.post("/{property_id}/details", response_model=DetailsDetail)
async def save_details(property_id: uuid.UUID, payload: DetailsSave, request: Request):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        record = await database.get(ListingDetails, parent.id, with_for_update=True)
        if (
            parent.state != "draft"
            or payload.expected_property_version != parent.version
            or payload.expected_version != (record.version if record else 0)
        ):
            raise HTTPException(
                409, "This draft or its choices changed or are archived. Reload before saving."
            )
        if record is None:
            record = ListingDetails(property_id=parent.id, version=1)
            database.add(record)
        else:
            record.version += 1
        for name in DetailsFields.model_fields:
            setattr(record, name, getattr(payload, name))
        record.updated_at = parent.updated_at = datetime.now(UTC)
        # A monotonic parent version prevents reverting choices from reviving old requests.
        parent.version += 1
        event(database, parent, context.user, "updated")
        await database.flush()
        listing_details.record_event(database, parent, record, context.user)
        await database.flush()
        return listing_details.detail(parent, record)
