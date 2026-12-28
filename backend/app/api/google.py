"""Google sign-in, connection and confirmation for ordinary accounts (SRS-A-002)."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from anyio import to_thread
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, SecretStr
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.core.auth_security import PASSWORD_HASHER
from app.core.permissions import is_staff
from app.models.auth import AuthAuditLog, ExternalIdentity, GoogleAttempt, User, UserRole
from app.schemas.auth import EmptyInput, MessageResponse
from app.services import google_sign_in as google
from app.services.auth import (
    create_session,
    enforce_limits,
    lookup_session,
    require_csrf,
    roles_for,
    session_factory,
    set_session_cookie,
    source_address,
)
from app.services.google_sign_in import GoogleFailure, confirm_identity

router = APIRouter(prefix="/auth/google", tags=["accounts"])
PURPOSES = {"sign_in", "link", "confirm"}


class GoogleStatus(BaseModel):
    enabled: bool
    linked: bool = False
    has_password: bool = True


class UnlinkInput(EmptyInput):
    password: SecretStr | None = None


def ordinary(context) -> bool:
    return context is not None and context.user is not None and not is_staff(context.roles)


def leave(path: str, outcome: str) -> RedirectResponse:
    return RedirectResponse(f"{path}?google={outcome}", status_code=303)


def enabled_settings(request: Request):
    settings = request.app.state.settings
    if not settings.google_enabled:
        raise HTTPException(404, "Not found.")
    return settings


async def linked_identity(database, user_id):
    return await database.scalar(
        select(ExternalIdentity).where(
            ExternalIdentity.user_id == user_id, ExternalIdentity.provider == "google"
        )
    )


@router.get("", response_model=GoogleStatus)
async def status(request: Request) -> GoogleStatus:
    settings = request.app.state.settings
    async with session_factory(request)() as database, database.begin():
        context = await lookup_session(request, database)
        if not ordinary(context):
            return GoogleStatus(enabled=settings.google_enabled)
        identity = await linked_identity(database, context.user.id)
        return GoogleStatus(
            enabled=settings.google_enabled,
            linked=identity is not None,
            has_password=context.user.has_password,
        )


@router.get("/start")
async def start(request: Request, purpose: str = "sign_in", goal: str | None = None):
    settings = enabled_settings(request)
    if purpose not in PURPOSES:
        raise HTTPException(404, "Not found.")
    if purpose == "sign_in" and goal is not None and goal not in google.SIGN_IN_GOALS:
        goal = None
    if purpose == "confirm" and goal not in google.CONFIRM_PAGES:
        raise HTTPException(404, "Not found.")
    if purpose == "link":
        goal = None
    factory = session_factory(request)
    await enforce_limits(
        factory,
        [("google-start-ip", source_address(request), settings.google_sign_in_limit, 900)],
    )
    now = datetime.now(UTC)
    state, nonce, verifier = google.new_attempt_values()
    async with factory() as database, database.begin():
        context = await lookup_session(request, database)
        signed_in = context is not None and context.user is not None
        if purpose == "sign_in" and signed_in:
            return RedirectResponse("/account", status_code=303)
        if purpose != "sign_in":
            if not signed_in:
                return RedirectResponse("/login", status_code=303)
            if not ordinary(context):
                return leave("/account/security", "staff")
            identity = await linked_identity(database, context.user.id)
            if purpose == "link" and identity is not None:
                return leave("/account/security", "already_linked")
            if purpose == "confirm" and identity is None:
                return leave(google.CONFIRM_PAGES[goal], "not_linked")
        # Housekeeping: unfinished attempts are kept for at most a day.
        await database.execute(
            delete(GoogleAttempt).where(GoogleAttempt.expires_at < now - timedelta(days=1))
        )
        database.add(
            GoogleAttempt(
                state_hash=google.digest(state),
                nonce=nonce,
                code_verifier=verifier,
                purpose=purpose,
                goal=goal,
                session_id=context.record.id if purpose != "sign_in" else None,
                user_id=context.user.id if purpose != "sign_in" else None,
                created_at=now,
                expires_at=now + google.ATTEMPT_LIFETIME,
            )
        )
    response = RedirectResponse(
        google.authorization_url(settings, state, nonce, verifier, purpose), status_code=303
    )
    response.set_cookie(
        settings.google_cookie_name,
        state,
        max_age=int(google.ATTEMPT_LIFETIME.total_seconds()),
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return response


def finish_page(attempt) -> str:
    if attempt is None or attempt.purpose == "sign_in":
        return "/login"
    if attempt.purpose == "confirm":
        return google.CONFIRM_PAGES.get(attempt.goal, "/account")
    return "/account/security"


@router.get("/callback")
async def callback(
    request: Request,
    state: str | None = None,
    code: str | None = None,
    error: str | None = None,
):
    settings = enabled_settings(request)
    cookie = request.cookies.get(settings.google_cookie_name)
    factory = session_factory(request)
    now = datetime.now(UTC)
    attempt = None
    if google.state_matches(cookie, state):
        # The attempt is used up first, in its own transaction, so it can never be replayed.
        async with factory() as database, database.begin():
            attempt = await database.scalar(
                select(GoogleAttempt)
                .where(GoogleAttempt.state_hash == google.digest(state))
                .with_for_update()
            )
            if attempt is None or attempt.used_at is not None or attempt.expires_at <= now:
                attempt = None
            else:
                attempt.used_at = now
    if attempt is None:
        response = leave("/login", "failed")
    elif error is not None:
        response = leave(finish_page(attempt), "cancelled")
    else:
        try:
            token = await google.exchange(request, code or "", attempt.code_verifier)
            claims = google.check_claims(token, settings, attempt.nonce, datetime.now(UTC))
            response = await finish(request, attempt, claims)
        except GoogleFailure:
            response = leave(finish_page(attempt), "failed")
    response.delete_cookie(
        settings.google_cookie_name,
        path="/",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return response


async def finish(request: Request, attempt, claims) -> RedirectResponse:
    factory = session_factory(request)
    if attempt.purpose == "sign_in":
        return await sign_in(request, attempt, claims)
    async with factory() as database, database.begin():
        context = await lookup_session(request, database)
        page = finish_page(attempt)
        if (
            not ordinary(context)
            or context.record.id != attempt.session_id
            or context.user.id != attempt.user_id
        ):
            return leave("/login", "failed")
        owner = await database.scalar(
            select(ExternalIdentity).where(
                ExternalIdentity.provider == "google", ExternalIdentity.subject == claims.subject
            )
        )
        if attempt.purpose == "link":
            if owner is not None:
                mine = owner.user_id == context.user.id
                return leave(page, "already_linked" if mine else "taken")
            if await linked_identity(database, context.user.id) is not None:
                return leave(page, "already_linked")
            database.add(
                ExternalIdentity(
                    user_id=context.user.id,
                    provider="google",
                    subject=claims.subject,
                    email_at_link=claims.email,
                    linked_at=datetime.now(UTC),
                )
            )
            database.add(AuthAuditLog(user_id=context.user.id, action="google_linked"))
            return leave(page, "linked")
        # Confirmation: this browser just completed a Google sign-in (state cookie, PKCE and
        # nonce) for the same linked account. Decision 235: an older Google sign-in time is
        # accepted, because Google rarely asks a signed-in browser again and refusing it made
        # the button unusable.
        if owner is None or owner.user_id != context.user.id:
            return leave(page, "different")
        context.record.google_confirmed_at = datetime.now(UTC)
        return leave(page, "confirmed")


async def sign_in(request: Request, attempt, claims) -> RedirectResponse:
    settings = request.app.state.settings
    factory = session_factory(request)
    destination = google.SIGN_IN_GOALS.get(attempt.goal, "/account")
    unusable = await to_thread.run_sync(
        PASSWORD_HASHER.hash,
        secrets.token_urlsafe(32),
        limiter=request.app.state.password_limiter,
    )
    async with factory() as database, database.begin():
        context = await lookup_session(request, database)
        if context is not None and context.user is not None:
            return RedirectResponse("/account", status_code=303)
        identity = await database.scalar(
            select(ExternalIdentity).where(
                ExternalIdentity.provider == "google", ExternalIdentity.subject == claims.subject
            )
        )
        if identity is not None:
            user = await database.scalar(
                select(User).where(User.id == identity.user_id).with_for_update(key_share=True)
            )
            roles = await roles_for(database, user)
            if user.status != "active" or not roles or is_staff(roles):
                return leave("/login", "unavailable")
        else:
            if await database.scalar(select(User.id).where(User.email == claims.email)):
                # Never merge by email (SRS 11): the owner links Google while signed in.
                return leave("/login", "exists")
            if not settings.self_registration:
                return leave("/login", "closed")
            user_id = await database.scalar(
                insert(User)
                .values(
                    id=uuid.uuid4(),
                    full_name=claims.name,
                    email=claims.email,
                    password_hash=unusable,
                    has_password=False,
                    email_verified_at=datetime.now(UTC),
                )
                .on_conflict_do_nothing(index_elements=[User.email])
                .returning(User.id)
            )
            if user_id is None:
                return leave("/login", "exists")
            user = await database.get(User, user_id)
            roles = ["tenant"]
            database.add(UserRole(user_id=user_id, role="tenant"))
            database.add(
                ExternalIdentity(
                    user_id=user_id,
                    provider="google",
                    subject=claims.subject,
                    email_at_link=claims.email,
                    linked_at=datetime.now(UTC),
                )
            )
            database.add(AuthAuditLog(user_id=user_id, action="registered"))
            database.add(AuthAuditLog(user_id=user_id, action="google_linked"))
        if context is not None:
            context.record.revoked_at = datetime.now(UTC)
        secret = create_session(database, user, roles=roles)
        database.add(AuthAuditLog(user_id=user.id, action="login"))
    response = RedirectResponse(destination, status_code=303)
    set_session_cookie(response, settings, secret)
    return response


@router.post("/unlink", response_model=MessageResponse)
async def unlink(payload: UnlinkInput, request: Request) -> MessageResponse:
    async with session_factory(request)() as database, database.begin():
        context = await require_csrf(request, database)
        if not ordinary(context):
            raise HTTPException(401, "Sign in to continue.")
        identity = await linked_identity(database, context.user.id)
        if identity is None:
            raise HTTPException(409, "Google is not connected to this account.")
        if not context.user.has_password:
            raise HTTPException(
                409, "Set a password first (Forgot password), so you can still sign in."
            )
        await confirm_identity(request, context, payload.password)
        await database.delete(identity)
        database.add(AuthAuditLog(user_id=context.user.id, action="google_unlinked"))
    return MessageResponse(message="Google is no longer connected.")
