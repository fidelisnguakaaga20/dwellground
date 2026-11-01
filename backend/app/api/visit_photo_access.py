"""Dedicated temporary access to prepared synthetic visit photographs."""

import uuid

from fastapi import APIRouter, HTTPException, Request, Response

from app.api.evidence_access import Choices, Empty, GrantDetail, GrantRequest
from app.services import visit_photo_access as access
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(
    prefix="/auth/visit-photo-access", tags=["temporary synthetic visit-photo viewing"]
)


async def quota(request):
    factory = session_factory(request)
    async with factory() as db, db.begin():
        actor = require_permission(await require_csrf(request, db), "visit_photos:read")
        actor_id = actor.user.id
    await enforce_limits(
        factory,
        [
            (
                "visit-photo-access-actor",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )


@router.get("/{property_id}", response_model=Choices)
async def choices(property_id: uuid.UUID, request: Request):
    settings = request.app.state.settings
    async with session_factory(request)() as db, db.begin():
        actor = require_permission(await lookup_session(request, db), "visit_photos:read")
        ctx = await access.context(db, actor, property_id, settings)
        items = await access.choices(db, ctx, settings)
        result = Choices(
            items=items, context_digest=ctx[2].context_digest, server_time=access.now()
        )
    access.check_time(settings, ctx[-1])
    return result


@router.post("/{property_id}/grants", response_model=GrantDetail)
async def issue(property_id: uuid.UUID, payload: GrantRequest, request: Request):
    await quota(request)
    settings = request.app.state.settings
    async with session_factory(request)() as db, db.begin():
        actor = require_permission(await require_csrf(request, db), "visit_photos:read")
        ctx = await access.context(db, actor, property_id, settings)
        grant = await access.issue(
            db, actor, ctx, payload.resource_id, payload.expected_context, settings
        )
        result = GrantDetail(id=grant.id, expires_at=grant.expires_at, server_time=access.now())
    access.check_time(settings, result.expires_at)
    return result


@router.post("/grants/{grant_id}/read", response_class=Response)
async def read(grant_id: uuid.UUID, payload: Empty, request: Request):
    await quota(request)
    settings, failure = request.app.state.settings, None
    async with session_factory(request)() as db, db.begin():
        actor = require_permission(await require_csrf(request, db), "visit_photos:read")
        candidate = await access.own_grant(db, actor, grant_id, lock=False)
        property_id, page_id = candidate.property_id, candidate.page_id
        try:
            async with db.begin_nested():
                # Source locks precede grant locks, matching lifecycle revocation.
                ctx = await access.context(db, actor, property_id, settings)
                await access.resource(db, ctx, page_id, settings)
                grant = await access.own_grant(db, actor, grant_id)
                data, deadline = await access.read(db, actor, ctx, grant, settings)
        except HTTPException as error:
            failure = error
            grant = await access.own_grant(db, actor, grant_id)
            await access.history(db, grant)
            if grant.revoked_at is None:
                await access.record(db, grant, "denied")
    if failure:
        raise failure
    access.check_time(settings, deadline)
    return Response(
        data,
        media_type="image/webp",
        headers={
            "Content-Disposition": 'inline; filename="private-visit-review.webp"',
            "Referrer-Policy": "no-referrer",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.post("/grants/{grant_id}/revoke")
async def revoke(grant_id: uuid.UUID, payload: Empty, request: Request):
    async with session_factory(request)() as db, db.begin():
        actor = require_permission(await require_csrf(request, db), "visit_photos:read")
        grant = await access.own_grant(db, actor, grant_id)
        await access.history(db, grant)
        if grant.revoked_at is None:
            await access.record(db, grant, "revoked")
    return {"revoked": True}
