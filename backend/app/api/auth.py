"""Registration and session endpoints; privileged staff remain blocked pending MFA."""

import uuid
from datetime import UTC, datetime

from anyio import to_thread
from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.auth_security import PASSWORD_HASHER, csrf_for_session, password_matches
from app.core.permissions import is_staff
from app.models.auth import AuthAuditLog, AuthSession, User, UserRole
from app.schemas.auth import (
    CsrfResponse,
    CurrentUser,
    EmptyInput,
    LoginInput,
    MessageResponse,
    RegistrationInput,
)
from app.services.auth import (
    clear_session_cookie,
    create_session,
    enforce_limits,
    lookup_session,
    public_user,
    require_csrf,
    roles_for,
    session_factory,
    set_session_cookie,
    source_address,
)
from app.services.challenges import issue_challenge
from app.services.local_mail import synthetic_recipient
from app.services.mfa import verify_factor

router = APIRouter(prefix="/auth", tags=["accounts"])
REGISTRATION_MESSAGE = "Registration received. You can try signing in with your email and password."
LOGIN_ERROR = "Email or password is incorrect."


@router.get("/csrf", response_model=CsrfResponse)
async def csrf(request: Request, response: Response) -> CsrfResponse:
    factory = session_factory(request)
    settings = request.app.state.settings
    await enforce_limits(
        factory,
        [
            ("csrf-ip", source_address(request), settings.auth_csrf_ip_limit, 60),
        ],
    )
    created = False
    async with factory() as database, database.begin():
        context = await lookup_session(request, database)
        if context is None:
            secret = create_session(database, None)
            created = True
        else:
            secret = context.secret
    if created:
        set_session_cookie(response, settings, secret)
    return CsrfResponse(csrf_token=csrf_for_session(secret))


@router.post("/register", response_model=MessageResponse, status_code=202)
async def register(payload: RegistrationInput, request: Request) -> MessageResponse:
    settings = request.app.state.settings
    if not settings.self_registration:
        # Live test (decision 165): invited test accounts only, so no real addresses arrive.
        raise HTTPException(
            403,
            "Sign-up is by invitation during the live test. "
            "Ask the DWELLGROUND team for a test account.",
        )
    factory = session_factory(request)
    await enforce_limits(
        factory,
        [
            ("register-ip", source_address(request), settings.auth_register_ip_limit, 3600),
        ],
    )
    async with factory() as database, database.begin():
        context = await require_csrf(request, database)
        if context.user is not None:
            raise HTTPException(409, "Sign out before registering another account.")
        encoded = await to_thread.run_sync(
            PASSWORD_HASHER.hash,
            payload.password.get_secret_value(),
            limiter=request.app.state.password_limiter,
        )
        statement = (
            insert(User)
            .values(
                id=uuid.uuid4(),
                full_name=payload.full_name,
                email=payload.email,
                password_hash=encoded,
            )
            .on_conflict_do_nothing(index_elements=[User.email])
            .returning(User.id)
        )
        user_id = await database.scalar(statement)
        if user_id is not None:
            database.add(UserRole(user_id=user_id, role="tenant"))
            database.add(AuthAuditLog(user_id=user_id, action="registered"))
            if synthetic_recipient(payload.email):
                user = await database.get(User, user_id)
                await issue_challenge(database, request, user, "verify_email")
    return MessageResponse(message=REGISTRATION_MESSAGE)


@router.post("/login", response_model=CurrentUser)
async def login(payload: LoginInput, request: Request, response: Response) -> CurrentUser:
    factory = session_factory(request)
    settings = request.app.state.settings
    await enforce_limits(
        factory,
        [
            ("login-ip", source_address(request), settings.auth_login_ip_limit, 900),
            ("login-account", payload.email, settings.auth_login_account_limit, 900),
        ],
    )
    async with factory() as database, database.begin():
        context = await require_csrf(request, database)
        if context.user is not None:
            raise HTTPException(409, "Sign out before signing in again.")
        user = await database.scalar(
            select(User).where(User.email == payload.email).with_for_update()
        )
        encoded = user.password_hash if user is not None else request.app.state.dummy_password_hash
        matches = await to_thread.run_sync(
            password_matches,
            encoded,
            payload.password.get_secret_value(),
            limiter=request.app.state.password_limiter,
        )
        roles = await roles_for(database, user) if user is not None else []
        if not matches or user is None or user.status != "active" or not roles:
            raise HTTPException(401, LOGIN_ERROR)
        staff = is_staff(roles)
        if staff and not await verify_factor(
            database,
            user,
            payload.mfa_code.get_secret_value() if payload.mfa_code is not None else None,
            settings,
        ):
            raise HTTPException(401, LOGIN_ERROR)
        if PASSWORD_HASHER.check_needs_rehash(user.password_hash):
            user.password_hash = await to_thread.run_sync(
                PASSWORD_HASHER.hash,
                payload.password.get_secret_value(),
                limiter=request.app.state.password_limiter,
            )
        context.record.revoked_at = datetime.now(UTC)
        remembered = payload.remember_me and not staff
        secret = create_session(database, user, remembered, roles=roles, mfa_authenticated=staff)
        database.add(AuthAuditLog(user_id=user.id, action="login"))
        profile = public_user(user, roles)
    set_session_cookie(response, settings, secret, remembered)
    return profile


@router.get("/me", response_model=CurrentUser)
async def me(request: Request) -> CurrentUser:
    factory = session_factory(request)
    async with factory() as database, database.begin():
        context = await lookup_session(request, database)
        if context is None or context.user is None:
            raise HTTPException(401, "Sign in to continue.")
        return public_user(context.user, context.roles)


@router.post("/logout", response_model=MessageResponse)
async def logout(payload: EmptyInput, request: Request, response: Response) -> MessageResponse:
    factory = session_factory(request)
    async with factory() as database, database.begin():
        context = await require_csrf(request, database)
        if context.user is None:
            raise HTTPException(401, "Sign in to continue.")
        context.record.revoked_at = datetime.now(UTC)
        database.add(AuthAuditLog(user_id=context.user.id, action="logout"))
    clear_session_cookie(response, request.app.state.settings)
    return MessageResponse(message="Signed out.")


@router.post("/logout-all", response_model=MessageResponse)
async def logout_all(payload: EmptyInput, request: Request, response: Response) -> MessageResponse:
    factory = session_factory(request)
    async with factory() as database, database.begin():
        context = await require_csrf(request, database)
        if context.user is None:
            raise HTTPException(401, "Sign in to continue.")
        await database.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == context.user.id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=datetime.now(UTC))
        )
        database.add(AuthAuditLog(user_id=context.user.id, action="logout_all"))
    clear_session_cookie(response, request.app.state.settings)
    return MessageResponse(message="Signed out on all devices.")
