"""Owner-only availability declarations. These endpoints never publish an offer."""

import uuid
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.models.availability import RentalAvailability
from app.schemas.availability import AvailabilityDetail, AvailabilitySave
from app.services import availability, saved_updates
from app.services.auth import lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import owned, write_limits

router = APIRouter(prefix="/landlord/properties", tags=["private rental availability"])


@router.get("/{property_id}/availability", response_model=AvailabilityDetail)
async def read_availability(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        property_record = await owned(database, context.user, property_id)
        offer = await availability.current_offer(database, property_record)
        declaration = (
            await database.get(RentalAvailability, offer.id) if offer is not None else None
        )
        return availability.detail(property_record, offer, declaration, availability.utc_now())


@router.post("/{property_id}/availability", response_model=AvailabilityDetail)
async def save_availability(property_id: uuid.UUID, payload: AvailabilitySave, request: Request):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        property_record = await owned(database, context.user, property_id)
        offer = await availability.current_offer(database, property_record)
        if property_record.state != "draft" or offer is None or offer.state != "draft":
            raise HTTPException(409, "Save rental terms for an active private draft first.")
        declaration = await database.scalar(
            select(RentalAvailability)
            .where(RentalAvailability.offer_id == offer.id)
            .with_for_update()
        )
        if (
            payload.expected_property_version != property_record.version
            or payload.expected_offer_version != offer.version
            or payload.expected_version != (declaration.version if declaration is not None else 0)
        ):
            raise HTTPException(
                409, "Property, terms or availability changed. Reload before saving."
            )
        now = availability.utc_now()
        if declaration is None:
            declaration = RentalAvailability(offer_id=offer.id, version=1)
            database.add(declaration)
        else:
            declaration.version += 1
        declaration.state = payload.state
        declaration.property_version = property_record.version
        declaration.offer_version = offer.version
        declaration.declared_at = now
        declaration.expires_at = (
            now + timedelta(days=request.app.state.settings.rental_availability_days)
            if payload.state == "available"
            else None
        )
        # Flush the parent before its audit child; a later failure rolls back both.
        await database.flush()
        availability.record_event(database, declaration, context.user, "declared")
        await database.flush()
        # Decision 243: renters who saved a live house hear that it is no longer free.
        if payload.state in ("rented", "withdrawn") and await saved_updates.is_listed(
            database, property_id
        ):
            await saved_updates.tell_savers(
                database, property_id, property_record.owner_id, "saved_gone"
            )
        return availability.detail(property_record, offer, declaration, now)
