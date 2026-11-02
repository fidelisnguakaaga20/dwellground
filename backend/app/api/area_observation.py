"""Public approved area guides and restricted staff observation review."""

import uuid

from fastapi import APIRouter, Query, Request
from sqlalchemy import true

from app.models.area_observation import AreaAssignment, AreaObservation
from app.schemas.area_observation import (
    ObservationCreate,
    ObservationDecision,
    ObservationDetail,
    ObservationPage,
    ObservationQueuePage,
    ObservationWithdraw,
    PlaceOption,
    PlacePage,
    PublicAreaDetail,
    PublicAreaList,
)
from app.schemas.area_work import (
    AssignmentCancel,
    AssignmentCreate,
    AssignmentDetail,
    AssignmentPage,
    CorrectionCreate,
    CorrectionDecision,
    OwnCorrection,
    OwnCorrectionPage,
    ReporterPage,
    ReporterReference,
    StaffCorrection,
    StaffCorrectionPage,
)
from app.services import area_observation as areas
from app.services import area_work as work
from app.services.auth import (
    enforce_limits,
    lookup_session,
    require_csrf,
    session_factory,
    source_address,
)
from app.services.mfa import require_permission

router = APIRouter(tags=["reviewed area guides"])
STAFF = "/auth/area-observations"
SUBMIT = "area_observations:submit"
REVIEW = "area_observations:review"
DUTIES = "/auth/area-assignments"
CORRECTIONS = "/auth/area-corrections"
REQUEST = "area_corrections:submit"


async def public_quota(request):
    await enforce_limits(
        session_factory(request),
        [
            (
                "area-read-ip",
                source_address(request),
                request.app.state.settings.area_public_read_ip_limit,
                60,
            )
        ],
    )


async def staff_quota(request, permission):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(await require_csrf(request, database), permission).user.id
    await enforce_limits(
        factory,
        [
            (
                "area-observation-actor",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )


async def correction_quota(request):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(await require_csrf(request, database), REQUEST).user.id
    await enforce_limits(
        factory,
        [
            (
                "area-correction-actor",
                str(actor_id),
                request.app.state.settings.area_correction_limit,
                3600,
            )
        ],
    )


@router.get("/areas", response_model=PublicAreaList)
async def public_areas(request: Request):
    await public_quota(request)
    async with session_factory(request)() as database, database.begin():
        return PublicAreaList(items=await areas.public_list(database))


@router.get("/areas/{area_id}", response_model=PublicAreaDetail)
async def public_area(area_id: uuid.UUID, request: Request, page: int = Query(1, ge=1, le=10000)):
    await public_quota(request)
    async with session_factory(request)() as database, database.begin():
        return await areas.public_detail(database, area_id, page)


@router.get(STAFF + "/places", response_model=PlacePage)
async def places(request: Request, page: int = Query(1, ge=1, le=10000)):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), REVIEW)
        items, more = await areas.places(database, page)
        return PlacePage(
            items=[PlaceOption(id=node, label=label) for node, label in items],
            page=page,
            has_more=more,
        )


@router.get(STAFF + "/mine", response_model=ObservationPage)
async def mine(request: Request, page: int = Query(1, ge=1, le=10000)):
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await lookup_session(request, database), SUBMIT)
        items, more = await areas.listing(
            database,
            AreaObservation.submitter_id == actor.user.id,
            (AreaObservation.created_at.desc(), AreaObservation.id),
            page,
        )
        return ObservationPage(items=items, page=page, has_more=more)


@router.get(STAFF + "/queue", response_model=ObservationQueuePage)
async def queue(request: Request, page: int = Query(1, ge=1, le=10000)):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), REVIEW)
        items, more = await areas.queue_items(database, page)
        return ObservationQueuePage(items=items, page=page, has_more=more)


@router.post(STAFF, response_model=ObservationDetail)
async def submit(payload: ObservationCreate, request: Request):
    await staff_quota(request, SUBMIT)
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), SUBMIT)
        await areas.writes_enabled(database, request.app.state.settings)
        return await areas.submit(database, actor.user, payload)


@router.post(STAFF + "/{observation_id}/withdraw", response_model=ObservationDetail)
async def withdraw(observation_id: uuid.UUID, payload: ObservationWithdraw, request: Request):
    await staff_quota(request, SUBMIT)
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), SUBMIT)
        await areas.writes_enabled(database, request.app.state.settings)
        return await areas.withdraw(database, actor.user, observation_id, payload.expected_version)


@router.post(STAFF + "/{observation_id}/decision", response_model=ObservationDetail)
async def decide(observation_id: uuid.UUID, payload: ObservationDecision, request: Request):
    await staff_quota(request, REVIEW)
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), REVIEW)
        await areas.writes_enabled(database, request.app.state.settings)
        return await areas.decide(database, actor.user, observation_id, payload)


@router.get(DUTIES + "/reporters", response_model=ReporterPage)
async def reporters(request: Request, page: int = Query(1, ge=1, le=10000)):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), REVIEW)
        items, more = await work.reporters(database, page)
        return ReporterPage(
            items=[ReporterReference(id=value) for value in items], page=page, has_more=more
        )


@router.get(DUTIES + "/mine", response_model=AssignmentPage)
async def own_assignments(request: Request, page: int = Query(1, ge=1, le=10000)):
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await lookup_session(request, database), SUBMIT)
        items, more = await work.assignment_list(
            database, AreaAssignment.assignee_id == actor.user.id, page
        )
        return AssignmentPage(items=items, page=page, has_more=more)


@router.get(DUTIES, response_model=AssignmentPage)
async def open_assignments(request: Request, page: int = Query(1, ge=1, le=10000)):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), REVIEW)
        items, more = await work.assignment_list(database, true(), page)
        return AssignmentPage(items=items, page=page, has_more=more)


@router.post(DUTIES, response_model=AssignmentDetail)
async def assign(payload: AssignmentCreate, request: Request):
    await staff_quota(request, REVIEW)
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), REVIEW)
        await areas.writes_enabled(database, request.app.state.settings)
        return await work.create_assignment(database, actor.user, payload)


@router.post(DUTIES + "/{assignment_id}/cancel", response_model=AssignmentDetail)
async def cancel_assignment(assignment_id: uuid.UUID, payload: AssignmentCancel, request: Request):
    await staff_quota(request, REVIEW)
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), REVIEW)
        await areas.writes_enabled(database, request.app.state.settings)
        return await work.cancel_assignment(
            database, actor.user, assignment_id, payload.expected_version
        )


@router.post(CORRECTIONS, response_model=OwnCorrection)
async def request_correction(payload: CorrectionCreate, request: Request):
    await correction_quota(request)
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), REQUEST)
        await areas.writes_enabled(database, request.app.state.settings)
        return await work.submit_correction(database, actor.user, payload)


@router.get(CORRECTIONS + "/mine", response_model=OwnCorrectionPage)
async def own_corrections(request: Request, page: int = Query(1, ge=1, le=10000)):
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await lookup_session(request, database), REQUEST)
        items, more = await work.own_corrections(database, actor.user, page)
        return OwnCorrectionPage(items=items, page=page, has_more=more)


@router.get(CORRECTIONS + "/queue", response_model=StaffCorrectionPage)
async def correction_queue(request: Request, page: int = Query(1, ge=1, le=10000)):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), REVIEW)
        items, more = await work.correction_queue(database, page)
        return StaffCorrectionPage(items=items, page=page, has_more=more)


@router.get(CORRECTIONS + "/upheld", response_model=StaffCorrectionPage)
async def upheld_corrections(request: Request, page: int = Query(1, ge=1, le=10000)):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), REVIEW)
        items, more = await work.upheld_corrections(database, page)
        return StaffCorrectionPage(items=items, page=page, has_more=more)


@router.post(CORRECTIONS + "/{correction_id}/decision", response_model=StaffCorrection)
async def decide_correction(
    correction_id: uuid.UUID, payload: CorrectionDecision, request: Request
):
    await staff_quota(request, REVIEW)
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), REVIEW)
        await areas.writes_enabled(database, request.app.state.settings)
        return await work.decide_correction(database, actor.user, correction_id, payload)
