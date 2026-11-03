"""Independent administrator review of submitted findings; no publication or file reader."""

import uuid

from fastapi import APIRouter, HTTPException, Request

from app.schemas.verification_finding import Category, FindingDecision, FindingReview
from app.services import evidence_access as access
from app.services import verification_finding as findings
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(prefix="/auth/finding-reviews", tags=["independent finding review"])
PERMISSION = "verification_findings:review"


@router.get("/{property_id}", response_model=FindingReview)
async def read(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await lookup_session(request, database), PERMISSION)
        return await findings.review(database, actor, property_id, request.app.state.settings)


@router.post("/{property_id}/{category}/decide", response_model=FindingReview)
async def decide(
    property_id: uuid.UUID, category: Category, payload: FindingDecision, request: Request
):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(await require_csrf(request, database), PERMISSION).user.id
    settings = request.app.state.settings
    await enforce_limits(
        factory,
        [("finding-review-actor", str(actor_id), settings.auth_admin_mutation_limit, 900)],
    )
    async with factory() as database:
        async with database.begin():
            actor = require_permission(await require_csrf(request, database), PERMISSION)
            item, ctx, head, previous, read = await findings.review_item(
                database, actor, property_id, category, settings
            )
            findings.expected(payload, item, ctx)
            allowed = item.can_accept if payload.decision == "accept" else item.can_return
            if not allowed:
                raise HTTPException(
                    409,
                    "Review the current source yourself first, or reload: the finding may be "
                    "stale, expired or already decided.",
                )
            snapshot = {key: getattr(previous, key) for key in findings.SNAPSHOT}
            if payload.decision == "accept" and read is not None:
                key = "review_grant_id" if previous.grant_id else "review_visit_grant_id"
                snapshot[key] = read.id
            if payload.decision == "return":
                snapshot["return_reason"] = payload.return_reason
            action = "accepted" if payload.decision == "accept" else "returned"
            event = await findings.append(
                database, property_id, category, head, actor.user.id, action, snapshot
            )
            access.check_time(settings, ctx[-1])
            response = await findings.review(database, actor, property_id, settings)
            saved = next(row for row in response.items if row.category == category)
            if saved.effective_state != action or (
                action == "accepted" and findings.now() >= event.expires_at
            ):
                raise HTTPException(
                    409, "The finding or source changed during review. Reload before continuing."
                )
            access.check_time(settings, ctx[-1])
        if findings.now() >= ctx[-1]:
            raise HTTPException(
                409,
                "The decision may have been recorded but its deadline passed. Reload the review.",
            )
        return response
