"""Verifier compensation and payment-status metadata; no payment, payout or publication."""

import uuid

from fastapi import APIRouter, Path, Request

from app.schemas.compensation import CompensationAction, CompensationView
from app.services import compensation
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(prefix="/auth/verification-compensation", tags=["verifier compensation"])
PERMISSION = "verification_compensation:access"


@router.get("/{property_id}", response_model=CompensationView)
async def read(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await lookup_session(request, database), PERMISSION)
        return await compensation.view(database, actor, property_id, request.app.state.settings)


@router.post("/{property_id}/{assignment_version}/act", response_model=CompensationView)
async def act(
    property_id: uuid.UUID,
    payload: CompensationAction,
    request: Request,
    assignment_version: int = Path(ge=2, le=1_000_000),
):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(await require_csrf(request, database), PERMISSION).user.id
    settings = request.app.state.settings
    await enforce_limits(
        factory,
        [("compensation-actor", str(actor_id), settings.auth_admin_mutation_limit, 900)],
    )
    async with factory() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), PERMISSION)
        return await compensation.act(
            database, actor, property_id, assignment_version, payload, settings
        )
