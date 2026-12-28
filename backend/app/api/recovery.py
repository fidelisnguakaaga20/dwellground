"""Local-test verification and recovery. No providers, mailbox endpoints, or MFA bypass."""

from datetime import UTC, datetime
from time import monotonic

from anyio import sleep, to_thread
from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select, update

from app.core.auth_security import PASSWORD_HASHER
from app.models.auth import AuthAuditLog, AuthChallenge, AuthSession, PhoneChallenge, User
from app.schemas.auth import ChallengeInput, EmailInput, MessageResponse, ResetPasswordInput
from app.services.auth import (
    clear_session_cookie,
    enforce_limits,
    require_csrf,
    session_factory,
    source_address,
)
from app.services.challenges import consume_candidate, eligible_user, issue_challenge

router = APIRouter(prefix="/auth", tags=["account recovery"])
# Same words whether or not the account exists, so the page never reveals who has one.
REQUEST_MESSAGE = "If this account is eligible, a link has been placed in the local test mailbox."
SENT_MESSAGE = "If this account is eligible, we have emailed a link. Check your spam folder too."


def request_message(settings) -> str:
    """Real email in use: say it was emailed; local testing: point to the test mailbox."""
    return SENT_MESSAGE if settings.smtp_enabled else REQUEST_MESSAGE


async def request_challenge(payload: EmailInput, request: Request, purpose: str) -> MessageResponse:
    started = monotonic()
    factory = session_factory(request)
    settings = request.app.state.settings
    await enforce_limits(
        factory,
        [
            (f"{purpose}-ip", source_address(request), settings.auth_challenge_ip_limit, 3600),
            (f"{purpose}-account", payload.email, settings.auth_challenge_account_limit, 3600),
        ],
    )
    async with factory() as database, database.begin():
        context = await require_csrf(request, database)
        # A logged-in account cannot acquire locks on someone else's account.
        if context.user is None or context.user.email == payload.email:
            user = await database.scalar(
                select(User).where(User.email == payload.email).with_for_update()
            )
            if await eligible_user(database, user, request.app.state.mailbox) and not (
                purpose == "verify_email" and user.email_verified_at is not None
            ):
                await issue_challenge(database, request, user, purpose)
    # Equal minimum duration for ordinary eligible/unknown/inactive request paths.
    # No claim of perfect timing indistinguishability under resource contention.
    await sleep(max(0, 0.3 - (monotonic() - started)))
    return MessageResponse(message=request_message(request.app.state.settings))


@router.post("/email-verification/request", response_model=MessageResponse, status_code=202)
async def request_verification(payload: EmailInput, request: Request) -> MessageResponse:
    return await request_challenge(payload, request, "verify_email")


@router.post("/password-reset/request", response_model=MessageResponse, status_code=202)
async def request_reset(payload: EmailInput, request: Request) -> MessageResponse:
    return await request_challenge(payload, request, "reset_password")


async def consume_limit(request: Request) -> None:
    await enforce_limits(
        session_factory(request),
        [
            (
                "challenge-consume-ip",
                source_address(request),
                request.app.state.settings.auth_challenge_consume_limit,
                900,
            ),
        ],
    )


@router.post("/email-verification/confirm", response_model=MessageResponse)
async def confirm_verification(payload: ChallengeInput, request: Request) -> MessageResponse:
    await consume_limit(request)
    async with session_factory(request)() as database, database.begin():
        context = await require_csrf(request, database)
        user, challenge = await consume_candidate(
            database, context, payload.token.get_secret_value(), "verify_email"
        )
        now = datetime.now(UTC)
        challenge.consumed_at = now
        user.email_verified_at = now
        user.updated_at = now
        database.add(AuthAuditLog(user_id=user.id, action="email_verified"))
    return MessageResponse(message="Email verified. You can sign in to view your account.")


@router.post("/password-reset/confirm", response_model=MessageResponse)
async def confirm_reset(
    payload: ResetPasswordInput, request: Request, response: Response
) -> MessageResponse:
    await consume_limit(request)
    async with session_factory(request)() as database, database.begin():
        context = await require_csrf(request, database)
        if context.user is not None:
            raise HTTPException(409, "Sign out before resetting a password.")
        user, _ = await consume_candidate(
            database, context, payload.token.get_secret_value(), "reset_password"
        )
        encoded = await to_thread.run_sync(
            PASSWORD_HASHER.hash,
            payload.password.get_secret_value(),
            limiter=request.app.state.password_limiter,
        )
        now = datetime.now(UTC)
        user.password_hash = encoded
        user.has_password = True
        user.updated_at = now
        await database.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await database.execute(
            update(AuthChallenge)
            .where(AuthChallenge.user_id == user.id, AuthChallenge.consumed_at.is_(None))
            .values(consumed_at=now)
        )
        context.record.revoked_at = now
        await database.execute(
            update(PhoneChallenge)
            .where(PhoneChallenge.user_id == user.id, PhoneChallenge.consumed_at.is_(None))
            .values(consumed_at=now)
        )
        database.add(AuthAuditLog(user_id=user.id, action="password_reset"))
        # Notification delivery failure rolls back the password and all revocations.
        await request.app.state.mailbox.deliver(user.email, "password_changed")
    clear_session_cookie(response, request.app.state.settings)
    return MessageResponse(message="Password reset. Sign in with your new password.")
