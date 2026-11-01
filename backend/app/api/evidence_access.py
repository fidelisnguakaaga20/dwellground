"""Temporary synthetic staff access to safe derivatives, never originals."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.services import evidence_access as access
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(prefix="/auth/evidence-access", tags=["temporary synthetic staff viewing"])
Category = Literal["photo_review", "identity", "letting_authority"]


class GrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: uuid.UUID
    expected_context: str = Field(pattern=r"^[0-9a-f]{64}$")


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Choice(BaseModel):
    id: uuid.UUID
    page: int


class Choices(BaseModel):
    items: list[Choice]
    context_digest: str
    server_time: datetime
    synthetic_only: Literal[True] = True
    real_access_enabled: Literal[False] = False


class GrantDetail(BaseModel):
    id: uuid.UUID
    expires_at: datetime
    server_time: datetime


async def quota(request):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "photo_review:read")
        actor_id = actor.user.id
    await enforce_limits(
        factory,
        [
            (
                "evidence-access-actor",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )


@router.get("/{property_id}/{category}", response_model=Choices)
async def choices(property_id: uuid.UUID, category: Category, request: Request):
    settings = request.app.state.settings
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(
            await lookup_session(request, database), access.permission(category)
        )
        ctx = await access.context(database, actor, property_id, category, settings)
        items = await access.choices(database, ctx, category, settings)
        return Choices(items=items, context_digest=ctx[2].context_digest, server_time=access.now())


@router.post("/{property_id}/{category}/grants", response_model=GrantDetail)
async def issue(
    property_id: uuid.UUID, category: Category, payload: GrantRequest, request: Request
):
    await quota(request)
    settings = request.app.state.settings
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(
            await require_csrf(request, database), access.permission(category)
        )
        ctx = await access.context(database, actor, property_id, category, settings)
        grant = await access.issue(
            database, actor, ctx, category, payload.resource_id, payload.expected_context, settings
        )
        result = GrantDetail(id=grant.id, expires_at=grant.expires_at, server_time=access.now())
    access.check_time(settings, result.expires_at)
    return result


@router.post("/grants/{grant_id}/read", response_class=Response)
async def read(grant_id: uuid.UUID, payload: Empty, request: Request):
    await quota(request)
    settings = request.app.state.settings
    failure = None
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "photo_review:read")
        grant = await access.own_grant(database, actor, grant_id)
        await access.history(database, grant)
        try:
            # A late expiry must roll back any optimistic read receipt before denial.
            async with database.begin_nested():
                data, deadline = await access.read(database, actor, grant, settings)
        except HTTPException as error:
            failure = error
            await database.refresh(grant)
            if grant.revoked_at is None:
                await access.record(database, grant, "denied")
    if failure is not None:
        raise failure
    access.check_time(settings, deadline)
    return Response(
        data,
        media_type="image/webp",
        headers={
            "Content-Disposition": 'inline; filename="private-review.webp"',
            "Referrer-Policy": "no-referrer",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.post("/grants/{grant_id}/revoke")
async def revoke(grant_id: uuid.UUID, payload: Empty, request: Request):
    # Issuance/read exhaustion must not prevent closing one's own grant.
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "photo_review:read")
        grant = await access.own_grant(database, actor, grant_id)
        await access.history(database, grant)
        if grant.revoked_at is None:
            await access.record(database, grant, "revoked")
    return {"revoked": True}
