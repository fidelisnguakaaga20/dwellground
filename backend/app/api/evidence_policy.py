"""Restricted policy metadata and safe owner status; no document/file operations."""

import uuid

from fastapi import APIRouter, Query, Request

from app.schemas.evidence_policy import (
    EvidencePolicyDetail,
    EvidencePolicyHistory,
    EvidencePolicySave,
    OwnerEvidenceStatus,
)
from app.services import evidence_policy
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import owned

router = APIRouter(tags=["evidence operating metadata"])


@router.get("/auth/evidence-policy", response_model=EvidencePolicyDetail)
async def read_policy(request: Request):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), "evidence_policy:manage")
        return evidence_policy.detail(await evidence_policy.current(database))


@router.get("/auth/evidence-policy/history", response_model=EvidencePolicyHistory)
async def read_history(request: Request, page: int = Query(1, ge=1, le=50)):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), "evidence_policy:manage")
        rows = list(reversed(await evidence_policy.checked_history(database)))
        now = evidence_policy.utc_now()
        offset = (page - 1) * 20
        return EvidencePolicyHistory(
            items=[evidence_policy.detail(row, now=now) for row in rows[offset : offset + 20]],
            page=page,
            has_more=len(rows) > offset + 20,
        )


@router.post("/auth/evidence-policy", response_model=EvidencePolicyDetail)
async def write_policy(payload: EvidencePolicySave, request: Request):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "evidence_policy:manage")
        actor_id = actor.user.id
    await enforce_limits(
        factory,
        [
            (
                "evidence-policy-write",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )
    async with factory() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "evidence_policy:manage")
        return await evidence_policy.save(database, actor.user, payload)


@router.get(
    "/landlord/properties/{property_id}/evidence-status", response_model=OwnerEvidenceStatus
)
async def owner_evidence_status(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        await owned(database, context.user, property_id)
        return evidence_policy.owner_status(await evidence_policy.current(database))
