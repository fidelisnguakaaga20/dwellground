"""Ordinary-account lifecycle; staff/founder administration is deliberately excluded."""

import uuid

from anyio import to_thread
from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import select

from app.core.auth_security import password_matches
from app.models.auth import AccountClosureRequest, AccountLifecycleEvent, User
from app.schemas.auth import MessageResponse
from app.schemas.lifecycle import (
    AccountPage,
    ClosureInput,
    LifecycleItem,
    LifecyclePage,
    ManagedAccount,
    StatusInput,
)
from app.services.auth import (
    clear_session_cookie,
    enforce_limits,
    lookup_session,
    require_csrf,
    session_factory,
    source_address,
)
from app.services.lifecycle import (
    ordinary_account_clause,
    record_change,
    require_ordinary,
    revoke_account_credentials,
)
from app.services.mfa import require_permission
from app.services.property import archive_owned_drafts

router = APIRouter(prefix="/auth", tags=["account lifecycle"])


def managed(user: User, closure: AccountClosureRequest | None) -> ManagedAccount:
    return ManagedAccount(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        status=user.status,
        version=user.lifecycle_version,
        closure_requested_at=closure.created_at if closure is not None else None,
    )


async def mutation_identity(request: Request, permission: str):
    # Release the identity connection before durable quotas; works with a pool of one.
    factory = session_factory(request)
    async with factory() as database, database.begin():
        context = require_permission(await require_csrf(request, database), permission)
        return context.user.id


@router.post("/closure-request", response_model=MessageResponse, status_code=202)
async def request_closure(payload: ClosureInput, request: Request, response: Response):
    user_id = await mutation_identity(request, "account:own")
    factory = session_factory(request)
    settings = request.app.state.settings
    await enforce_limits(
        factory,
        [
            ("closure-ip", source_address(request), settings.auth_closure_ip_limit, 900),
            ("closure-account", str(user_id), settings.auth_closure_account_limit, 900),
        ],
    )
    async with factory() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "account:own")
        require_ordinary(context.roles)
        matches = await to_thread.run_sync(
            password_matches,
            context.user.password_hash,
            payload.password.get_secret_value(),
            limiter=request.app.state.password_limiter,
        )
        if not matches:
            raise HTTPException(400, "The current password is incorrect.")
        context.user.status = "closed"
        record_change(database, context.user, context.user, "closure_requested", "user_requested")
        database.add(AccountClosureRequest(user_id=context.user.id))
        await archive_owned_drafts(database, context.user)
        await revoke_account_credentials(database, context.user)
    clear_session_cookie(response, settings)
    return MessageResponse(
        message="Closure requested. Account access is closed and all sessions are revoked. "
        "You can reopen it within 30 days. After that, your name, contact details and "
        "messages are removed; records have not been erased yet."
    )


@router.get("/admin/accounts", response_model=AccountPage)
async def accounts(
    request: Request,
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
) -> AccountPage:
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), "ordinary_accounts:manage")
        rows = (
            await database.execute(
                select(User, AccountClosureRequest)
                .outerjoin(AccountClosureRequest, AccountClosureRequest.user_id == User.id)
                .where(ordinary_account_clause())
                .order_by(User.created_at.desc(), User.id)
                .offset((page - 1) * page_size)
                .limit(page_size + 1)
            )
        ).all()
        return AccountPage(
            items=[managed(user, closure) for user, closure in rows[:page_size]],
            page=page,
            page_size=page_size,
            has_more=len(rows) > page_size,
        )


@router.post("/admin/accounts/{user_id}/status", response_model=ManagedAccount)
async def change_status(user_id: uuid.UUID, payload: StatusInput, request: Request):
    actor_id = await mutation_identity(request, "ordinary_accounts:manage")
    factory = session_factory(request)
    await enforce_limits(
        factory,
        [
            (
                "account-status-actor",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )
    async with factory() as database, database.begin():
        context = require_permission(
            await require_csrf(request, database), "ordinary_accounts:manage"
        )
        user = await database.scalar(
            select(User).where(User.id == user_id, ordinary_account_clause()).with_for_update()
        )
        if user is None:
            raise HTTPException(404, "Account not found.")
        if (
            user.lifecycle_version != payload.expected_version
            or user.status == "closed"
            or user.status == payload.status
        ):
            raise HTTPException(
                409, "Account state changed or this transition is unavailable. Refresh the list."
            )
        user.status = payload.status
        record_change(
            database,
            user,
            context.user,
            "suspended" if payload.status == "suspended" else "reactivated",
            payload.reason,
        )
        await revoke_account_credentials(database, user)
        return managed(user, await database.get(AccountClosureRequest, user.id))


@router.get("/admin/accounts/{user_id}/events", response_model=LifecyclePage)
async def events(
    user_id: uuid.UUID,
    request: Request,
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
) -> LifecyclePage:
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), "ordinary_accounts:manage")
        user = await database.scalar(
            select(User.id).where(User.id == user_id, ordinary_account_clause())
        )
        if user is None:
            raise HTTPException(404, "Account not found.")
        rows = (
            await database.scalars(
                select(AccountLifecycleEvent)
                .where(AccountLifecycleEvent.user_id == user_id)
                .order_by(AccountLifecycleEvent.version.desc())
                .offset((page - 1) * page_size)
                .limit(page_size + 1)
            )
        ).all()
        return LifecyclePage(
            items=[
                LifecycleItem(
                    id=row.id,
                    actor_user_id=row.actor_user_id,
                    user_id=row.user_id,
                    action=row.action,
                    reason=row.reason,
                    version=row.version,
                    created_at=row.created_at,
                )
                for row in rows[:page_size]
            ],
            page=page,
            page_size=page_size,
            has_more=len(rows) > page_size,
        )
