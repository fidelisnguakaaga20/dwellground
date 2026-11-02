"""Synthetic preliminary findings; no final review, collection or file reader."""

import uuid
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request

from app.schemas.verification_finding import (
    Category,
    FindingChecklist,
    FindingMutation,
    FindingSave,
)
from app.services import evidence_access as access
from app.services import evidence_policy
from app.services import verification_finding as findings
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(prefix="/auth/verification-findings", tags=["preliminary verifier findings"])
PERMISSION = "verification_findings:write"


@router.get("/{property_id}", response_model=FindingChecklist)
async def read(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await lookup_session(request, database), PERMISSION)
        return await findings.checklist(database, actor, property_id, request.app.state.settings)


async def mutate(request, property_id, category, payload, action):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(await require_csrf(request, database), PERMISSION).user.id
    await enforce_limits(
        factory,
        [
            (
                "verification-finding-actor",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )
    settings = request.app.state.settings
    async with factory() as database:
        async with database.begin():
            actor = require_permission(await require_csrf(request, database), PERMISSION)
            current, ctx, head, previous, visits = await findings.load(
                database, actor, property_id, category, settings
            )
            findings.expected(payload, current, ctx)
            if action == "draft":
                if not current.can_save:
                    raise HTTPException(
                        409,
                        "Withdraw the submitted finding before editing, "
                        "or reload its current state.",
                    )
                if category != "property_visit" and payload.reason == "visit_pending":
                    raise HTTPException(422, "Only the visit check can await a visit.")
                grant, visit_grant, binding, read_at = None, None, None, None
                if payload.resource_id and category == "property_visit":
                    visit_grant, binding, read_at = await findings.recent_visit_source(
                        database, actor, ctx, visits, payload.resource_id, settings
                    )
                elif payload.resource_id:
                    grant, binding, read_at = await findings.recent_source(
                        database, actor, ctx, category, payload.resource_id, settings
                    )
                timestamp = findings.now()
                if (
                    read_at is not None
                    and not timestamp - timedelta(minutes=15) <= read_at <= timestamp
                ):
                    raise HTTPException(409, "Review the current source again before saving.")
                snapshot = dict(
                    review_version=ctx[2].review_version,
                    assignment_version=ctx[3].version,
                    context_digest=ctx[2].context_digest,
                    policy_version=ctx[4].version,
                    policy_digest=ctx[4].digest,
                    owner_id=ctx[0].id,
                    verifier_id=actor.user.id,
                    grant_id=grant.id if grant else None,
                    visit_grant_id=visit_grant.id if visit_grant else None,
                    binding_digest=binding,
                    attested=payload.attested,
                    outcome=payload.outcome,
                    reason=payload.reason,
                    observed_at=timestamp,
                    expires_at=min(
                        timestamp + timedelta(days=findings.days(category)),
                        evidence_policy.values(ctx[4]).valid_until,
                    ),
                )
            else:
                if not (current.can_submit if action == "submitted" else current.can_withdraw):
                    raise HTTPException(
                        409,
                        "This finding is stale, expired or already handled. Reload the checklist.",
                    )
                if action == "submitted" and (previous.grant_id or previous.visit_grant_id):
                    if previous.grant_id:
                        grant = await database.get(access.EvidenceAccessGrant, previous.grant_id)
                        recent = await findings.recently_read(
                            database, actor, grant, access.history
                        )
                    else:
                        grant = await database.get(
                            findings.VisitPhotoAccessGrant, previous.visit_grant_id
                        )
                        recent = await findings.recently_read(
                            database, actor, grant, findings.visit_access.history
                        )
                    if not recent:
                        raise HTTPException(
                            409,
                            "Review this material again and save a fresh draft before submission.",
                        )
                snapshot = {key: getattr(previous, key) for key in findings.SNAPSHOT}
            event = await findings.append(
                database, property_id, category, head, actor.user.id, action, snapshot
            )
            access.check_time(settings, ctx[-1])
            response = await findings.checklist(database, actor, property_id, settings)
            saved = next(item for item in response.items if item.category == category)
            if action in findings.ACTIVE and (
                saved.effective_state != action or findings.now() >= event.expires_at
            ):
                raise HTTPException(
                    409, "The finding or source changed during saving. Reload before continuing."
                )
            access.check_time(settings, ctx[-1])
        if findings.now() >= ctx[-1] or (
            action in findings.ACTIVE and findings.now() >= event.expires_at
        ):
            raise HTTPException(
                409,
                "The result may have been recorded but its deadline passed. Reload the checklist.",
            )
        return response


@router.post("/{property_id}/{category}/save", response_model=FindingChecklist)
async def save(property_id: uuid.UUID, category: Category, payload: FindingSave, request: Request):
    return await mutate(request, property_id, category, payload, "draft")


@router.post("/{property_id}/{category}/submit", response_model=FindingChecklist)
async def submit(
    property_id: uuid.UUID, category: Category, payload: FindingMutation, request: Request
):
    return await mutate(request, property_id, category, payload, "submitted")


@router.post("/{property_id}/{category}/withdraw", response_model=FindingChecklist)
async def withdraw(
    property_id: uuid.UUID, category: Category, payload: FindingMutation, request: Request
):
    return await mutate(request, property_id, category, payload, "withdrawn")
