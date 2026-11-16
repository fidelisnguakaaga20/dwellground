"""The optional short-stay question (Stays Stage 0, SRS-A-001)."""

from fastapi import APIRouter, Request

from app.schemas.stay_demand import StayDemandCounts, StayDemandInput, StayDemandView
from app.services import enquiry, report, stay_demand
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(tags=["short-stay question"])
OWN = "/auth/stay-demand"


async def own_write(request, operation):
    """Ordinary accounts only (never staff), with CSRF and a per-account write limit."""
    async with session_factory(request)() as database, database.begin():
        user_id = enquiry.participant(await require_csrf(request, database)).id
    limit = request.app.state.settings.stay_demand_write_limit
    await enforce_limits(
        session_factory(request), [("stay-demand-write", str(user_id), limit, 900)]
    )
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await require_csrf(request, database))
        return await operation(database, user)


@router.get(OWN, response_model=StayDemandView)
async def my_answer(request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await stay_demand.mine(database, user)


@router.post(OWN, response_model=StayDemandView)
async def give_answer(payload: StayDemandInput, request: Request):
    return await own_write(
        request, lambda database, user: stay_demand.answer(database, user, payload)
    )


@router.post(OWN + "/remove", response_model=StayDemandView)
async def remove_answer(request: Request):
    return await own_write(request, lambda database, user: stay_demand.remove(database, user))


@router.get("/auth/moderation/stay-demand", response_model=StayDemandCounts)
async def answer_counts(request: Request):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), report.MODERATE)
        return await stay_demand.counts(database)
