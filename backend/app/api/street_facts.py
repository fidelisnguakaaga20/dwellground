"""Owners' street answers and renters' checks of them (SRS-A-004, decision 223)."""

import uuid

from fastapi import APIRouter, Request

from app.api.report import participant_write
from app.models.street_facts import StreetFacts
from app.schemas.street_facts import StreetCheckInput, StreetCheckStatus, StreetDetail, StreetSave
from app.services import enquiry, street_facts
from app.services.auth import lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import owned, write_limits

router = APIRouter(tags=["street answers"])
OWNER = "/landlord/properties/{property_id}/street"
RENTER = "/auth/viewings/{viewing_id}/street-check"


@router.get(OWNER, response_model=StreetDetail)
async def read_street(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        record = await database.get(StreetFacts, parent.id)
        return await street_facts.detail(database, parent, record)


@router.post(OWNER, response_model=StreetDetail)
async def save_street(property_id: uuid.UUID, payload: StreetSave, request: Request):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        return await street_facts.save(database, parent, context.user, payload)


@router.get(RENTER, response_model=StreetCheckStatus)
async def read_check(viewing_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await street_facts.status(database, user, viewing_id)


@router.post(RENTER, response_model=StreetCheckStatus)
async def give_check(viewing_id: uuid.UUID, payload: StreetCheckInput, request: Request):
    return await participant_write(
        request, lambda database, user: street_facts.give(database, user, viewing_id, payload)
    )
