"""Retention schedule, personal-data download and closure reopening (F29 first delivery)."""

from datetime import UTC, datetime

from anyio import to_thread
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.core.auth_security import password_matches
from app.models.auth import AccountClosureRequest, AuthAuditLog, User
from app.schemas.auth import MessageResponse
from app.schemas.privacy import ExportInput, ReopenInput, RetentionSchedule
from app.services import privacy_export, retention
from app.services.auth import (
    enforce_limits,
    require_csrf,
    roles_for,
    session_factory,
    source_address,
)
from app.services.lifecycle import record_change
from app.services.mfa import require_permission

router = APIRouter(tags=["privacy"])
REOPEN_ERROR = (
    "We could not reopen an account with those details. "
    "A closed account can be reopened for 30 days after closure."
)


@router.get("/privacy/retention", response_model=RetentionSchedule)
async def retention_schedule() -> RetentionSchedule:
    return retention.schedule()


@router.post("/auth/privacy/export")
async def export_my_data(payload: ExportInput, request: Request) -> JSONResponse:
    factory = session_factory(request)
    settings = request.app.state.settings
    async with factory() as database, database.begin():
        user_id = require_permission(await require_csrf(request, database), "account:own").user.id
    await enforce_limits(
        factory, [("privacy-export", str(user_id), settings.privacy_export_account_limit, 3600)]
    )
    async with factory() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "account:own")
        matches = await to_thread.run_sync(
            password_matches,
            context.user.password_hash,
            payload.password.get_secret_value(),
            limiter=request.app.state.password_limiter,
        )
        if not matches:
            raise HTTPException(400, "The current password is incorrect.")
        content = await privacy_export.export(database, context.user)
        database.add(AuthAuditLog(user_id=context.user.id, action="data_exported"))
    return JSONResponse(
        content,
        headers={
            "Content-Disposition": 'attachment; filename="dwellground-my-data.json"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/auth/closure-reopen", response_model=MessageResponse)
async def reopen(payload: ReopenInput, request: Request) -> MessageResponse:
    factory = session_factory(request)
    settings = request.app.state.settings
    await enforce_limits(
        factory,
        [
            ("reopen-ip", source_address(request), settings.auth_reopen_ip_limit, 900),
            ("reopen-account", payload.email, settings.auth_reopen_account_limit, 900),
        ],
    )
    async with factory() as database, database.begin():
        context = await require_csrf(request, database)
        if context.user is not None:
            raise HTTPException(409, "Sign out before reopening another account.")
        user = await database.scalar(
            select(User).where(User.email == payload.email).with_for_update()
        )
        closure = (
            await database.get(AccountClosureRequest, user.id, with_for_update=True)
            if user is not None
            else None
        )
        encoded = user.password_hash if user is not None else request.app.state.dummy_password_hash
        # Always check a password so timing does not reveal whether the account exists.
        matches = await to_thread.run_sync(
            password_matches,
            encoded,
            payload.password.get_secret_value(),
            limiter=request.app.state.password_limiter,
        )
        moment = datetime.now(UTC)
        eligible = (
            matches
            and user is not None
            and user.status == "closed"
            and closure is not None
            and closure.anonymised_at is None
            and closure.created_at > moment - retention.CLOSURE_GRACE
            and bool(await roles_for(database, user))
        )
        if not eligible:
            raise HTTPException(400, REOPEN_ERROR)
        user.status = "active"
        await database.delete(closure)
        record_change(database, user, user, "closure_cancelled", "user_requested")
    return MessageResponse(
        message="Your account is open again. Sign in to continue. "
        "Listing drafts archived when you closed the account stay archived."
    )
