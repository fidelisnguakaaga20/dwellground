"""Staff administration and recovery for sole-role privileged administrators (F28)."""

import uuid

from fastapi import APIRouter, Request

from app.schemas.staff import StaffAccount, StaffChange, StaffEvents, StaffInviteInput, StaffList
from app.services import staff
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(tags=["staff administration"])


async def charge(request):
    # Release the identity connection before the durable quota.
    async with session_factory(request)() as database, database.begin():
        user_id = require_permission(await require_csrf(request, database), staff.MANAGE).user.id
    await enforce_limits(
        session_factory(request),
        [("staff-admin", str(user_id), request.app.state.settings.auth_admin_mutation_limit, 900)],
    )


@router.get("/auth/staff", response_model=StaffList)
async def staff_accounts(request: Request):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), staff.MANAGE)
        return await staff.staff_list(database)


@router.post("/auth/staff", response_model=StaffAccount, status_code=201)
async def invite_staff(payload: StaffInviteInput, request: Request):
    await charge(request)
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), staff.MANAGE).user
        return await staff.invite(
            database,
            actor,
            payload,
            request.app.state.mailbox,
            request.app.state.password_limiter,
        )


@router.post("/auth/staff/{user_id}/change", response_model=StaffAccount)
async def change_staff(user_id: uuid.UUID, payload: StaffChange, request: Request):
    await charge(request)
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), staff.MANAGE).user
        return await staff.change(database, actor, user_id, payload, request.app.state.mailbox)


@router.get("/auth/staff/{user_id}/events", response_model=StaffEvents)
async def staff_events(user_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), staff.MANAGE)
        return await staff.events(database, user_id)
