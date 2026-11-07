"""Transactional registration/session helpers with durable throttling."""

import hmac
import ipaddress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request, Response
from sqlalchemy import case, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.auth_security import TOKEN_PATTERN, csrf_for_session, new_session_secret, secret_hash
from app.core.config import Settings
from app.core.permissions import is_staff, role_fingerprint
from app.models.auth import ROLE_VALUES, AuthRateLimit, AuthSession, StaffMfa, User, UserRole
from app.schemas.auth import CurrentUser


@dataclass
class SessionContext:
    record: AuthSession
    user: User | None
    roles: list[str]
    secret: str = field(repr=False)


def session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    factory = request.app.state.session_factory
    if factory is None:
        raise HTTPException(503, "The account service is temporarily unavailable.")
    return factory


def source_address(request: Request) -> str:
    # Unreviewed Forwarded/X-Forwarded-For values must not bypass throttling. Only the one
    # configured tunnel header is read, and only from a loopback peer (decision 165).
    peer = request.client.host if request.client is not None else "unknown"
    header = request.app.state.settings.client_address_header
    if header != "none" and peer in {"127.0.0.1", "::1"}:
        try:
            return str(ipaddress.ip_address(request.headers.get(header, "").strip()))
        except ValueError:
            pass
    return peer


async def enforce_limits(
    factory: async_sessionmaker[AsyncSession],
    limits: list[tuple[str, str, int, int]],
) -> None:
    now = datetime.now(UTC)
    retry_after = 0
    async with factory() as database, database.begin():
        for namespace, identifier, maximum, seconds in limits:
            cutoff = now - timedelta(seconds=seconds)
            reset = AuthRateLimit.window_started_at <= cutoff
            statement = insert(AuthRateLimit).values(
                key_hash=secret_hash(f"{namespace}:{identifier}"),
                window_started_at=now,
                attempts=1,
            )
            statement = statement.on_conflict_do_update(
                index_elements=[AuthRateLimit.key_hash],
                set_={
                    "window_started_at": case((reset, now), else_=AuthRateLimit.window_started_at),
                    "attempts": case((reset, 1), else_=AuthRateLimit.attempts + 1),
                },
            ).returning(AuthRateLimit.attempts, AuthRateLimit.window_started_at)
            result = (await database.execute(statement)).one()
            if result.attempts > maximum:
                remaining = (
                    result.window_started_at + timedelta(seconds=seconds) - now
                ).total_seconds()
                retry_after = max(retry_after, max(1, int(remaining) + 1))
    # This is deliberately outside the transaction: failures cannot roll back counters.
    if retry_after:
        raise HTTPException(
            429,
            "Too many attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )


async def roles_for(database: AsyncSession, user: User) -> list[str]:
    return list(
        (
            await database.scalars(
                select(UserRole.role).where(UserRole.user_id == user.id).order_by(UserRole.role)
            )
        ).all()
    )


async def lookup_session(request: Request, database: AsyncSession) -> SessionContext | None:
    settings: Settings = request.app.state.settings
    secret = request.cookies.get(settings.session_cookie_name, "")
    if not TOKEN_PATTERN.fullmatch(secret):
        return None
    candidate = (
        await database.execute(
            select(AuthSession.id, AuthSession.user_id).where(
                AuthSession.token_hash == secret_hash(secret)
            )
        )
    ).first()
    if candidate is None:
        return None
    user = None
    roles: list[str] = []
    # Consistent user-before-session lock order serializes logout-all without
    # deadlocking concurrent sessions belonging to the same account.
    if candidate.user_id is not None:
        user = await database.scalar(
            # Serialize identity/status/session work without blocking FK KEY SHARE
            # references from another actor's assignment audit transaction.
            select(User).where(User.id == candidate.user_id).with_for_update(key_share=True)
        )
        if user is None:
            return None
        roles = await roles_for(database, user)
        if user.status != "active" or not roles or not set(roles) <= set(ROLE_VALUES):
            return None
    record = await database.scalar(
        select(AuthSession)
        .where(AuthSession.id == candidate.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)
    if (
        record is None
        or record.revoked_at is not None
        or record.expires_at <= now
        or record.last_seen_at + timedelta(seconds=record.idle_timeout_seconds) <= now
    ):
        return None
    if user is not None:
        if record.role_fingerprint != role_fingerprint(roles):
            return None
        if is_staff(roles):
            factor = await database.get(StaffMfa, user.id)
            if (
                record.mfa_authenticated_at is None
                or record.remembered
                or settings.mfa_encryption_key is None
                or factor is None
                or factor.confirmed_at is None
                or record.mfa_authenticated_at < factor.confirmed_at
                or record.created_at + timedelta(hours=12) <= now
                or record.last_seen_at + timedelta(minutes=15) <= now
            ):
                return None
    record.last_seen_at = now
    return SessionContext(record=record, user=user, roles=roles, secret=secret)


async def require_csrf(request: Request, database: AsyncSession) -> SessionContext:
    context = await lookup_session(request, database)
    supplied = request.headers.get("x-csrf-token", "")
    if (
        context is None
        or len(supplied) != 64
        or any(character not in "0123456789abcdef" for character in supplied)
        or not hmac.compare_digest(supplied, csrf_for_session(context.secret))
    ):
        raise HTTPException(403, "Refresh the form and try again.")
    return context


def create_session(
    database: AsyncSession,
    user: User | None,
    remembered: bool = False,
    *,
    roles: list[str] | None = None,
    mfa_authenticated: bool = False,
) -> str:
    now = datetime.now(UTC)
    if user is None:
        absolute_seconds, idle_seconds = 15 * 60, 15 * 60
    elif roles is None:
        raise ValueError("An authenticated session requires its authoritative role snapshot.")
    elif is_staff(roles):
        if not mfa_authenticated:
            raise ValueError("Staff sessions require completed MFA.")
        absolute_seconds, idle_seconds, remembered = 12 * 3600, 15 * 60, False
    elif remembered:
        absolute_seconds, idle_seconds = 30 * 86400, 7 * 86400
    else:
        absolute_seconds, idle_seconds = 86400, 12 * 3600
    secret = new_session_secret()
    database.add(
        AuthSession(
            user_id=user.id if user is not None else None,
            token_hash=secret_hash(secret),
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(seconds=absolute_seconds),
            idle_timeout_seconds=idle_seconds,
            remembered=remembered,
            role_fingerprint=role_fingerprint(roles) if user is not None else None,
            mfa_authenticated_at=now if user is not None and mfa_authenticated else None,
        )
    )
    return secret


def set_session_cookie(
    response: Response, settings: Settings, secret: str, remembered: bool = False
) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        secret,
        max_age=30 * 86400 if remembered else None,
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def public_user(user: User, roles: list[str]) -> CurrentUser:
    return CurrentUser(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        roles=roles,
        email_verified=user.email_verified_at is not None,
        phone_verified=user.phone_verified_at is not None,
    )
