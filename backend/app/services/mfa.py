"""MFA factor verification and synthetic, infrastructure-controlled staff provisioning."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from anyio import to_thread
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_security import PASSWORD_HASHER, new_session_secret, secret_hash
from app.core.config import Settings
from app.core.mfa_security import accepted_counter, decrypt_secret
from app.core.permissions import is_staff
from app.models.auth import (
    STAFF_ROLES,
    AuthAuditLog,
    MfaBackupCode,
    StaffInvite,
    StaffMfa,
    User,
    UserRole,
)
from app.schemas.auth import RegistrationInput
from app.services.local_mail import synthetic_recipient


async def verify_factor(
    database: AsyncSession, user: User, supplied: str | None, settings: Settings
) -> bool:
    if supplied is None:
        return False
    factor = await database.scalar(
        select(StaffMfa).where(StaffMfa.user_id == user.id).with_for_update()
    )
    if factor is None or factor.confirmed_at is None:
        return False
    secret = decrypt_secret(settings, factor.secret_ciphertext)
    if len(supplied) == 32:
        backup = await database.scalar(
            select(MfaBackupCode)
            .where(
                MfaBackupCode.user_id == user.id,
                MfaBackupCode.token_hash == secret_hash(supplied),
                MfaBackupCode.used_at.is_(None),
            )
            .with_for_update()
        )
        if backup is None:
            return False
        backup.used_at = datetime.now(UTC)
        database.add(AuthAuditLog(user_id=user.id, action="mfa_backup_used"))
        return True
    counter = accepted_counter(secret, supplied, factor.last_counter)
    if counter is None:
        return False
    factor.last_counter = counter
    return True


def create_backup_codes(database: AsyncSession, user: User) -> list[str]:
    codes = [secrets.token_hex(16) for _ in range(8)]
    for code in codes:
        database.add(MfaBackupCode(user_id=user.id, token_hash=secret_hash(code)))
    return codes


async def provision_staff(
    database: AsyncSession, *, email: str, full_name: str, password: str, role: str
) -> str:
    # No HTTP handler calls this function. Its caller must guard the local DB.
    payload = RegistrationInput(email=email, full_name=full_name, password=password)
    RegistrationInput.staff_password(payload.password)
    if not synthetic_recipient(payload.email) or role not in STAFF_ROLES - {"research_analyst"}:
        raise ValueError(
            "Local staff provisioning requires a synthetic email and an M1 staff role."
        )
    encoded = await to_thread.run_sync(PASSWORD_HASHER.hash, payload.password.get_secret_value())
    identity = uuid.uuid4()
    inserted = await database.scalar(
        insert(User)
        .values(
            id=identity, full_name=payload.full_name, email=payload.email, password_hash=encoded
        )
        .on_conflict_do_nothing(index_elements=[User.email])
        .returning(User.id)
    )
    if inserted is None:
        raise ValueError("Account already exists; no account was promoted or overwritten.")
    token = new_session_secret()
    now = datetime.now(UTC)
    database.add(UserRole(user_id=identity, role=role))
    database.add(
        StaffInvite(
            user_id=identity,
            token_hash=secret_hash(token),
            created_at=now,
            expires_at=now + timedelta(hours=24),
        )
    )
    database.add(AuthAuditLog(user_id=identity, action="staff_provisioned"))
    return token


def require_permission(context, permission: str):
    from app.core.permissions import permissions_for

    if context is None or context.user is None:
        raise HTTPException(401, "Sign in to continue.")
    if permission not in permissions_for(context.roles):
        raise HTTPException(403, "You do not have permission to perform this action.")
    if is_staff(context.roles) and context.record.mfa_authenticated_at is None:
        raise HTTPException(403, "Staff MFA is required.")
    return context
