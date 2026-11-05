"""In-app notices, notice settings and administrator delivery visibility (F28)."""

import uuid

from fastapi import APIRouter, Request

from app.schemas.notice import (
    DeliveryList,
    DeliveryRetry,
    NoticeList,
    NoticeRead,
    PreferenceChange,
    PreferenceView,
)
from app.services import notice
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(tags=["notices"])


def account(context):
    """Any signed-in account has its own notices; staff included."""
    return require_permission(context, "account:own").user


async def charge(request, permission):
    settings = request.app.state.settings
    async with session_factory(request)() as database, database.begin():
        user_id = require_permission(await require_csrf(request, database), permission).user.id
    limit = (
        settings.auth_admin_mutation_limit
        if permission == notice.OPERATE
        else settings.notice_write_limit
    )
    await enforce_limits(
        session_factory(request), [(f"notice-write:{permission}", str(user_id), limit, 900)]
    )


@router.get("/auth/notices", response_model=NoticeList)
async def my_notices(request: Request):
    async with session_factory(request)() as database, database.begin():
        return await notice.mine(database, account(await lookup_session(request, database)))


@router.post("/auth/notices/read", response_model=NoticeList)
async def mark_notices_read(payload: NoticeRead, request: Request):
    await charge(request, "account:own")
    async with session_factory(request)() as database, database.begin():
        user = account(await require_csrf(request, database))
        return await notice.mark_read(database, user, payload)


@router.get("/auth/notice-settings", response_model=PreferenceView)
async def notice_settings(request: Request):
    async with session_factory(request)() as database, database.begin():
        user = account(await lookup_session(request, database))
        return await notice.preference_view(database, user)


@router.post("/auth/notice-settings", response_model=PreferenceView)
async def change_notice_settings(payload: PreferenceChange, request: Request):
    await charge(request, "account:own")
    async with session_factory(request)() as database, database.begin():
        user = account(await require_csrf(request, database))
        return await notice.change_preferences(database, user, payload)


@router.get("/auth/notice-deliveries", response_model=DeliveryList)
async def notice_deliveries(request: Request, failed: bool = True):
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), notice.OPERATE)
        return await notice.deliveries(database, failed_only=failed)


@router.post("/auth/notice-deliveries/{delivery_id}/retry", response_model=DeliveryList)
async def retry_notice_delivery(delivery_id: uuid.UUID, payload: DeliveryRetry, request: Request):
    await charge(request, notice.OPERATE)
    async with session_factory(request)() as database, database.begin():
        require_permission(await require_csrf(request, database), notice.OPERATE)
        return await notice.retry(database, delivery_id, payload)
