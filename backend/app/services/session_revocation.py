"""End every signed-in session at once, for breach containment (F30, decision 162)."""

from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import STAFF_ROLES, AuthAuditLog, AuthSession, UserRole

SCOPES = ("all", "staff")


def _target(scope: str, now: datetime):
    if scope not in SCOPES:
        raise ValueError("Choose the scope all or staff.")
    condition = [
        AuthSession.user_id.is_not(None),
        AuthSession.revoked_at.is_(None),
        AuthSession.expires_at > now,
    ]
    if scope == "staff":
        staff = select(UserRole.user_id).where(UserRole.role.in_(sorted(STAFF_ROLES)))
        condition.append(AuthSession.user_id.in_(staff))
    return condition


async def active_sessions(database: AsyncSession, scope: str, now: datetime | None = None):
    """Counts of active signed-in sessions and the people holding them; changes nothing."""
    now = now or datetime.now(UTC)
    row = (
        await database.execute(
            select(func.count(), func.count(func.distinct(AuthSession.user_id))).where(
                *_target(scope, now)
            )
        )
    ).one()
    return {"sessions": row[0], "people": row[1]}


async def end_sessions(database: AsyncSession, scope: str, now: datetime | None = None):
    """Revoke the scope's active sessions in one transaction and audit each person once.

    Everyone affected simply signs in again; nothing else about their account changes.
    """
    now = now or datetime.now(UTC)
    revoked = (
        (
            await database.execute(
                update(AuthSession)
                .where(*_target(scope, now))
                .values(revoked_at=now)
                .returning(AuthSession.user_id)
            )
        )
        .scalars()
        .all()
    )
    people = sorted(set(revoked), key=str)
    for user_id in people:
        database.add(AuthAuditLog(user_id=user_id, action="logout_all", created_at=now))
    return {"sessions": len(revoked), "people": len(people)}
