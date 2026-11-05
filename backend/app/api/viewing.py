"""Private viewing requests between a tenant and an owner, and the logged address release."""

import uuid

from fastapi import APIRouter, Request

from app.schemas.viewing import (
    ViewingAddress,
    ViewingChange,
    ViewingDetail,
    ViewingList,
    ViewingOutcome,
    ViewingPropose,
    ViewingStart,
)
from app.services import enquiry, viewing
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(tags=["viewings"])
VIEWINGS = "/auth/viewings"


async def write_quota(request, permission=None):
    """Checks the session and CSRF, then charges the per-account write limit."""
    async with session_factory(request)() as database, database.begin():
        context = await require_csrf(request, database)
        user = (
            require_permission(context, permission).user
            if permission
            else enquiry.participant(context)
        )
        user_id = user.id
    await enforce_limits(
        session_factory(request),
        [("viewing-write", str(user_id), request.app.state.settings.viewing_write_limit, 900)],
    )


async def act(request, viewing_id, action, payload):
    await write_quota(request)
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await require_csrf(request, database))
        return await viewing.change(database, user, viewing_id, action, payload)


@router.get(VIEWINGS, response_model=ViewingList)
async def my_viewings(request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await viewing.mine(database, user)


@router.post(VIEWINGS, response_model=ViewingDetail)
async def request_viewing(payload: ViewingStart, request: Request):
    await write_quota(request, viewing.REQUEST)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), viewing.REQUEST)
        return await viewing.start(database, context.user, payload)


@router.get(VIEWINGS + "/{viewing_id}", response_model=ViewingDetail)
async def read_viewing(viewing_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await viewing.detail(database, await viewing.owned(database, user, viewing_id), user)


@router.post(VIEWINGS + "/{viewing_id}/confirm", response_model=ViewingDetail)
async def confirm_viewing(viewing_id: uuid.UUID, payload: ViewingChange, request: Request):
    return await act(request, viewing_id, "confirm", payload)


@router.post(VIEWINGS + "/{viewing_id}/propose", response_model=ViewingDetail)
async def propose_viewing_time(viewing_id: uuid.UUID, payload: ViewingPropose, request: Request):
    return await act(request, viewing_id, "propose", payload)


@router.post(VIEWINGS + "/{viewing_id}/decline", response_model=ViewingDetail)
async def decline_viewing(viewing_id: uuid.UUID, payload: ViewingChange, request: Request):
    return await act(request, viewing_id, "decline", payload)


@router.post(VIEWINGS + "/{viewing_id}/cancel", response_model=ViewingDetail)
async def cancel_viewing(viewing_id: uuid.UUID, payload: ViewingChange, request: Request):
    return await act(request, viewing_id, "cancel", payload)


@router.post(VIEWINGS + "/{viewing_id}/outcome", response_model=ViewingDetail)
async def record_viewing_outcome(viewing_id: uuid.UUID, payload: ViewingOutcome, request: Request):
    action = "attended" if payload.attended else "not_attended"
    return await act(request, viewing_id, action, payload)


@router.post(VIEWINGS + "/{viewing_id}/address", response_model=ViewingAddress)
async def viewing_address(viewing_id: uuid.UUID, request: Request):
    await write_quota(request)
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await require_csrf(request, database))
        return await viewing.address(database, user, viewing_id)
