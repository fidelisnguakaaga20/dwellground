"""Authenticated initial phone verification, without live SMS or reassignment."""

import hmac
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.phone_security import NOT_OPEN, is_test_phone, new_phone_code, phone_code_digest
from app.models.auth import AuthAuditLog, PhoneChallenge, User
from app.schemas.auth import MessageResponse
from app.schemas.phone import PhoneConfirmInput, PhoneRequestInput, PhoneStatus
from app.services.auth import (
    enforce_limits,
    lookup_session,
    require_csrf,
    session_factory,
    source_address,
)
from app.services.google_sign_in import CONFIRMATION_LIFETIME, confirm_identity

router = APIRouter(prefix="/auth/phone-verification", tags=["phone verification"])
INVALID_CODE = "This code is invalid or unavailable. Request a new code if needed."
REQUEST_MESSAGE = "If eligible, a code has been placed in the local SMS test mailbox."
# Decision 234: a sign-in this recent already proved it is the person, so adding a first
# phone number does not ask again. Older sessions confirm with the password or Google.
FRESH_SIGN_IN = timedelta(minutes=15)


def require_account(context):
    if context is None or context.user is None:
        raise HTTPException(401, "Sign in to continue.")
    from app.core.permissions import is_staff

    if is_staff(context.roles):
        raise HTTPException(403, "This contact-verification workflow is for ordinary accounts.")
    return context.user


def otp_key(request: Request) -> str:
    key = request.app.state.settings.phone_otp_key
    if key is None:
        raise HTTPException(503, "The phone verification service is temporarily unavailable.")
    return key.get_secret_value()


def signed_in_recently(context) -> bool:
    return context.record.created_at > datetime.now(UTC) - FRESH_SIGN_IN


def confirm_needed(context) -> bool:
    """Whether a request now would ask for the password or a Google confirmation."""
    confirmed = context.record.google_confirmed_at
    fresh_google = confirmed is not None and confirmed > datetime.now(UTC) - CONFIRMATION_LIFETIME
    return not signed_in_recently(context) and not fresh_google


def live_challenge(challenge, context) -> bool:
    return (
        challenge is not None
        and challenge.session_id == context.record.id
        and challenge.consumed_at is None
        and challenge.attempts < 5
        and challenge.expires_at > datetime.now(UTC)
    )


@router.get("", response_model=PhoneStatus)
async def status(request: Request) -> PhoneStatus:
    async with session_factory(request)() as database, database.begin():
        context = await lookup_session(request, database)
        user = require_account(context)
        challenge = await database.scalar(
            select(PhoneChallenge).where(PhoneChallenge.user_id == user.id)
        )
        pending = user.verified_phone is None and live_challenge(challenge, context)
        return PhoneStatus(
            verified_phone=user.verified_phone,
            pending_phone=challenge.phone if pending else None,
            expires_at=challenge.expires_at if pending else None,
            attempts_remaining=5 - challenge.attempts if pending else 0,
            sms_available=request.app.state.settings.sms_enabled,
            confirm_needed=confirm_needed(context),
        )


@router.post("/request", response_model=MessageResponse, status_code=202)
async def request_code(payload: PhoneRequestInput, request: Request) -> MessageResponse:
    key = otp_key(request)
    settings = request.app.state.settings
    # Decision 213: real numbers only once a text provider is set up; test numbers always.
    if not settings.sms_enabled and not is_test_phone(payload.phone):
        raise HTTPException(422, NOT_OPEN)
    factory = session_factory(request)
    await enforce_limits(
        factory,
        [("phone-request-ip", source_address(request), settings.auth_phone_request_ip_limit, 3600)],
    )
    async with factory() as database, database.begin():
        context = await require_csrf(request, database)
        user = require_account(context)
        if user.email_verified_at is None:
            raise HTTPException(403, "Verify your email before verifying a phone number.")
        user_id = user.id
    # Release the connection before the independent quota transaction. Holding
    # one connection while waiting for a second can exhaust even a healthy pool.
    await enforce_limits(
        factory,
        [
            ("phone-request-user", str(user_id), settings.auth_phone_request_account_limit, 3600),
            ("phone-request-number", payload.phone, settings.auth_phone_request_number_limit, 3600),
        ],
    )
    async with factory() as database, database.begin():
        # Recheck credentials/session/account state after quota accounting; a
        # concurrent reset, sign-out or suspension must still prevent issuance.
        context = await require_csrf(request, database)
        user = require_account(context)
        if user.id != user_id or user.email_verified_at is None:
            raise HTTPException(403, "Verify your email before verifying a phone number.")
        # A typed password is always checked; without one, a recent sign-in is enough.
        if payload.password is not None or not signed_in_recently(context):
            await confirm_identity(request, context, payload.password, status=401)
        if user.verified_phone is not None:
            raise HTTPException(
                409, "Your phone is already verified. Replacement is not available yet."
            )
        challenge = await database.scalar(
            select(PhoneChallenge).where(PhoneChallenge.user_id == user.id).with_for_update()
        )
        now = datetime.now(UTC)
        if challenge is not None and challenge.created_at + timedelta(seconds=60) > now:
            remaining = (
                int((challenge.created_at + timedelta(seconds=60) - now).total_seconds()) + 1
            )
            raise HTTPException(
                429, "Wait before requesting another code.", headers={"Retry-After": str(remaining)}
            )
        # Never replace or transfer another account's verified number.
        claimed = await database.scalar(select(User.id).where(User.verified_phone == payload.phone))
        if claimed is None:
            if challenge is not None:
                await database.delete(challenge)
                await database.flush()
            identity = uuid.uuid4()
            code = new_phone_code()
            database.add(
                PhoneChallenge(
                    id=identity,
                    user_id=user.id,
                    session_id=context.record.id,
                    phone=payload.phone,
                    code_digest=phone_code_digest(
                        key, identity, user.id, context.record.id, payload.phone, code
                    ),
                    attempts=0,
                    created_at=now,
                    expires_at=now + timedelta(minutes=5),
                )
            )
            await database.flush()
            await request.app.state.sms_mailbox.deliver_code(payload.phone, code, str(identity))
    return MessageResponse(message=REQUEST_MESSAGE)


@router.post("/confirm", response_model=MessageResponse)
async def confirm_code(payload: PhoneConfirmInput, request: Request) -> MessageResponse:
    key = otp_key(request)
    factory = session_factory(request)
    await enforce_limits(
        factory,
        [
            (
                "phone-confirm-ip",
                source_address(request),
                request.app.state.settings.auth_phone_confirm_ip_limit,
                900,
            )
        ],
    )
    success = False
    async with factory() as database, database.begin():
        context = await require_csrf(request, database)
        user = require_account(context)
        if user.email_verified_at is None:
            raise HTTPException(403, "Verify your email before verifying a phone number.")
        challenge = await database.scalar(
            select(PhoneChallenge).where(PhoneChallenge.user_id == user.id).with_for_update()
        )
        if user.verified_phone is None and live_challenge(challenge, context):
            challenge.attempts += 1
            digest = phone_code_digest(
                key,
                challenge.id,
                user.id,
                context.record.id,
                challenge.phone,
                payload.code.get_secret_value(),
            )
            if hmac.compare_digest(challenge.code_digest, digest):
                now = datetime.now(UTC)
                try:
                    async with database.begin_nested():
                        await database.execute(
                            update(User)
                            .where(User.id == user.id)
                            .values(
                                verified_phone=challenge.phone,
                                phone_verified_at=now,
                                updated_at=now,
                            )
                        )
                    success = True
                    database.add(AuthAuditLog(user_id=user.id, action="phone_verified"))
                except IntegrityError:
                    # Another account won a concurrent initial claim. The unique
                    # database constraint is authoritative; ownership never transfers.
                    pass
                challenge.consumed_at = now
            elif challenge.attempts == 5:
                challenge.consumed_at = datetime.now(UTC)
    # A failure response must not roll back the durable attempt/consumption state.
    if not success:
        raise HTTPException(400, INVALID_CODE)
    return MessageResponse(message="Phone verified for this local test account.")
