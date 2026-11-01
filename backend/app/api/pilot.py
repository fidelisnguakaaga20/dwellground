"""Restricted pilot decisions and safe own-property readiness."""

import uuid

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import select

from app.models.geography import PropertyLocation
from app.models.pilot import PilotRevision
from app.schemas.pilot import CoverageDetail, PilotDetail, PilotHistory, PilotSave
from app.services import pilot
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import owned

router = APIRouter(tags=["pilot operating decisions"])


@router.get("/auth/pilot", response_model=PilotDetail)
async def read_pilot(request: Request):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), "pilot:manage")
        return pilot.detail(await pilot.current(database))


@router.get("/auth/pilot/history", response_model=PilotHistory)
async def read_history(request: Request, page: int = Query(1, ge=1, le=50000)):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), "pilot:manage")
        await pilot.current(database)
        rows = list(
            (
                await database.scalars(
                    select(PilotRevision)
                    .order_by(PilotRevision.version.desc())
                    .offset((page - 1) * 20)
                    .limit(21)
                )
            ).all()
        )
        try:
            return PilotHistory(
                items=[pilot.detail(row) for row in rows[:20]], page=page, has_more=len(rows) > 20
            )
        except ValueError:
            raise HTTPException(
                409, "Pilot decision history needs administrator attention."
            ) from None


@router.post("/auth/pilot", response_model=PilotDetail)
async def write_pilot(payload: PilotSave, request: Request):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(await require_csrf(request, database), "pilot:manage").user.id
    await enforce_limits(
        factory,
        [
            (
                "pilot-write-actor",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )
    async with factory() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "pilot:manage")
        return await pilot.save(database, actor.user, payload)


@router.get("/landlord/properties/{property_id}/coverage", response_model=CoverageDetail)
async def owner_coverage(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        location = await database.get(PropertyLocation, parent.id, with_for_update=True)
        return await pilot.coverage(database, parent, location, await pilot.current(database))
