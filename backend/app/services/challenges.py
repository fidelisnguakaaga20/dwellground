"""Purpose-bound challenges, serialized by account locks and never returned by APIs."""

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_security import new_session_secret, secret_hash
from app.models.auth import ORDINARY_ROLES, AuthChallenge, User
from app.services.auth import SessionContext, roles_for

INVALID_LINK = "This link is invalid or expired. Request a new one."


async def eligible_user(database: AsyncSession, user: User | None, mailbox=None) -> bool:
    """Active ordinary accounts; when issuing, also one the configured mailbox can reach."""
    if user is None or user.status != "active":
        return False
    if mailbox is not None and not mailbox.can_deliver(user.email):
        return False
    roles = await roles_for(database, user)
    return bool(roles) and set(roles) <= ORDINARY_ROLES


async def issue_challenge(
    database: AsyncSession, request: Request, user: User, purpose: str
) -> None:
    # Caller holds the user lock. Delivery failure aborts this entire transaction;
    # requesting another link never changes passwords, verification, or sessions.
    now = datetime.now(UTC)
    await database.execute(
        update(AuthChallenge)
        .where(
            AuthChallenge.user_id == user.id,
            AuthChallenge.purpose == purpose,
            AuthChallenge.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    secret = new_session_secret()
    database.add(
        AuthChallenge(
            user_id=user.id,
            purpose=purpose,
            email=user.email,
            token_hash=secret_hash(secret),
            created_at=now,
            expires_at=now + timedelta(minutes=15 if purpose == "reset_password" else 1440),
        )
    )
    await database.flush()
    await request.app.state.mailbox.deliver(user.email, purpose, secret)


async def consume_candidate(
    database: AsyncSession, context: SessionContext, token: str, purpose: str
) -> tuple[User, AuthChallenge]:
    candidate = (
        await database.execute(
            select(AuthChallenge.id, AuthChallenge.user_id).where(
                AuthChallenge.token_hash == secret_hash(token),
                AuthChallenge.purpose == purpose,
            )
        )
    ).first()
    if candidate is None or (context.user is not None and candidate.user_id != context.user.id):
        raise HTTPException(400, INVALID_LINK)
    # Same user-before-challenge order for issuance, consumption, and reset revocation.
    user = await database.scalar(select(User).where(User.id == candidate.user_id).with_for_update())
    challenge = await database.scalar(
        select(AuthChallenge)
        .where(AuthChallenge.id == candidate.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        not await eligible_user(database, user)
        or challenge is None
        or challenge.consumed_at is not None
        or challenge.expires_at <= datetime.now(UTC)
        or challenge.email != user.email
    ):
        raise HTTPException(400, INVALID_LINK)
    return user, challenge
