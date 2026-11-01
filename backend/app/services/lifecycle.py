"""Shared account eligibility, credential revocation and minimal lifecycle events."""

from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import (
    ORDINARY_ROLES,
    AccountLifecycleEvent,
    AuthChallenge,
    AuthSession,
    PhoneChallenge,
    User,
    UserRole,
)


def ordinary_account_clause():
    # Require at least one ordinary role and deny any additional/unknown role.
    return exists(select(UserRole.user_id).where(UserRole.user_id == User.id)) & ~exists(
        select(UserRole.user_id).where(
            UserRole.user_id == User.id, UserRole.role.not_in(ORDINARY_ROLES)
        )
    )


def require_ordinary(roles: list[str]) -> None:
    if not roles or not set(roles) <= ORDINARY_ROLES:
        raise HTTPException(403, "This operation is available only for ordinary accounts.")


async def revoke_account_credentials(database: AsyncSession, user: User) -> None:
    now = datetime.now(UTC)
    await database.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    for model in (AuthChallenge, PhoneChallenge):
        await database.execute(
            update(model)
            .where(model.user_id == user.id, model.consumed_at.is_(None))
            .values(consumed_at=now)
        )


def record_change(database: AsyncSession, user: User, actor: User, action: str, reason: str):
    user.lifecycle_version += 1
    user.updated_at = datetime.now(UTC)
    database.add(
        AccountLifecycleEvent(
            actor_user_id=actor.id,
            user_id=user.id,
            action=action,
            reason=reason,
            version=user.lifecycle_version,
        )
    )
