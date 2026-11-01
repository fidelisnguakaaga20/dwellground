"""Private synthetic visit proposals and explicit owner appointment decisions."""

import uuid

from fastapi import APIRouter, HTTPException, Request

from app.schemas.field_visit import VisitDecision, VisitDetail, VisitProposal
from app.services import field_visit
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(tags=["private verification visit consent"])
STAFF = "/auth/field-visits/{property_id}"
OWNER = "/landlord/properties/{property_id}/field-visit"


async def read(request, property_id, owner_view):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(
            await lookup_session(request, database),
            "properties:own" if owner_view else "field_visits:propose",
        )
        return (
            await field_visit.load(
                database, context.user, property_id, request.app.state.settings, owner_view
            )
        )[0]


@router.get(STAFF, response_model=VisitDetail)
async def staff_read(property_id: uuid.UUID, request: Request):
    return await read(request, property_id, False)


@router.get(OWNER, response_model=VisitDetail)
async def owner_read(property_id: uuid.UUID, request: Request):
    return await read(request, property_id, True)


async def mutate(request, property_id, payload, owner_view):
    permission = "properties:own" if owner_view else "field_visits:propose"
    factory = session_factory(request)
    # Cancellation must remain possible after ordinary mutation-quota exhaustion.
    cancelling = isinstance(payload, VisitDecision) and payload.action == "cancelled"
    async with factory() as database, database.begin():
        actor_id = require_permission(await require_csrf(request, database), permission).user.id
    if not cancelling:
        await enforce_limits(
            factory,
            [
                (
                    "field-visit-actor",
                    str(actor_id),
                    request.app.state.settings.property_write_limit,
                    900,
                )
            ],
        )
    async with factory() as database:
        async with database.begin():
            actor = require_permission(await require_csrf(request, database), permission).user
            view, head, previous, owner, duty = await field_visit.load(
                database, actor, property_id, request.app.state.settings, owner_view
            )
            field_visit.check_expected(payload, view)
            if cancelling:
                if not view.can_cancel:
                    raise HTTPException(409, "There is no active proposal or consent to cancel.")
                snapshot = {key: getattr(previous, key) for key in field_visit.SNAPSHOT}
                action = "cancelled"
            else:
                if not view.synthetic_mode:
                    raise HTTPException(
                        503,
                        "Real visit scheduling is disabled. "
                        "Only generated test appointments are available.",
                    )
                if owner_view:
                    if not (
                        view.can_consent if payload.action == "consented" else view.can_decline
                    ):
                        raise HTTPException(
                            409,
                            "This proposal is stale, started or already handled. "
                            "Reload before continuing.",
                        )
                    snapshot = {key: getattr(previous, key) for key in field_visit.SNAPSHOT}
                    action = payload.action
                else:
                    if not view.can_propose:
                        raise HTTPException(
                            409,
                            "A current accepted assignment and "
                            "fictional verified owner are required.",
                        )
                    now = field_visit.utc_now()
                    if not (
                        now < payload.starts_at < payload.ends_at <= view.deadline
                        and payload.ends_at - payload.starts_at <= field_visit.timedelta(hours=2)
                    ):
                        raise HTTPException(
                            422,
                            "Choose a future window of up to two hours ending before "
                            "the assignment and availability deadlines.",
                        )
                    snapshot = dict(
                        assignment_version=duty.version,
                        review_version=view.review_version,
                        context_digest=view.context_digest,
                        owner_id=owner.id,
                        verifier_id=duty.assignee_user_id,
                        starts_at=payload.starts_at,
                        ends_at=payload.ends_at,
                    )
                    action = "proposed"
            event = await field_visit.append(
                database, property_id, head, previous, actor.id, action, snapshot
            )
            response = (
                await field_visit.load(
                    database, actor, property_id, request.app.state.settings, owner_view
                )
            )[0]
            if not cancelling and (
                field_visit.utc_now() >= event.starts_at
                or response.effective_state not in {"proposed", "consented", "declined"}
                or not response.deadline
                or field_visit.utc_now() >= response.deadline
            ):
                raise HTTPException(
                    409, "The visit deadline or context changed. Reload before continuing."
                )
        # A delayed commit cannot turn an expired response into a success claim.
        if not cancelling and (
            field_visit.utc_now() >= event.starts_at or field_visit.utc_now() >= response.deadline
        ):
            raise HTTPException(
                409, "The result may have been recorded but its deadline passed. Reload the visit."
            )
        return response


@router.post(STAFF, response_model=VisitDetail)
async def propose(property_id: uuid.UUID, payload: VisitProposal, request: Request):
    return await mutate(request, property_id, payload, False)


@router.post(OWNER, response_model=VisitDetail)
async def decide(property_id: uuid.UUID, payload: VisitDecision, request: Request):
    return await mutate(request, property_id, payload, True)
