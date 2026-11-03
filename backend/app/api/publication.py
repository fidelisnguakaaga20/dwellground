"""Exact-version publication decisions and owner publication status."""

import uuid

from fastapi import APIRouter, Request

from app.schemas.publication import PublicationDecision, PublicationReview, PublicationStatus
from app.services import publication
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import owned

router = APIRouter(tags=["publication decisions"])
PERMISSION = "listings:approve"


@router.get("/auth/publication-decisions/{property_id}", response_model=PublicationReview)
async def read(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await lookup_session(request, database), PERMISSION)
        return await publication.administrator_view(
            database, actor, property_id, request.app.state.settings
        )


@router.post("/auth/publication-decisions/{property_id}/decide", response_model=PublicationReview)
async def decide(property_id: uuid.UUID, payload: PublicationDecision, request: Request):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(await require_csrf(request, database), PERMISSION).user.id
    settings = request.app.state.settings
    await enforce_limits(
        factory,
        [("publication-actor", str(actor_id), settings.auth_admin_mutation_limit, 900)],
    )
    async with factory() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), PERMISSION)
        return await publication.decide(database, actor, property_id, payload, settings)


@router.get("/landlord/properties/{property_id}/publication", response_model=PublicationStatus)
async def owner_status(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        return await publication.owner_status(database, parent)
