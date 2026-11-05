"""Least-privilege staff administration and recovery (F28 second delivery).

Only a sole-role privileged administrator may act, only on operational staff accounts
(one of administrator, property verifier or field reporter), and never on themselves.
Privileged, founder-private and mixed-role accounts stay with infrastructure provisioning.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from anyio import to_thread
from fastapi import HTTPException
from sqlalchemy import delete, exists, func, select
from sqlalchemy.exc import IntegrityError

from app.core.auth_security import PASSWORD_HASHER, new_session_secret, secret_hash
from app.models.area_observation import AreaAssignment
from app.models.assignment import VerificationAssignment
from app.models.auth import AuthAuditLog, MfaBackupCode, StaffInvite, StaffMfa, User, UserRole
from app.models.report import UserReport
from app.models.staff import OPERATIONAL_ROLES, StaffEvent
from app.schemas.staff import (
    OpenWork,
    StaffAccount,
    StaffEvents,
    StaffEventView,
    StaffList,
)
from app.services.lifecycle import revoke_account_credentials
from app.services.local_mail import synthetic_recipient

MANAGE = "staff:manage"
INVITE_LIFETIME = timedelta(hours=24)
MAX_VERSION = 10_000


def utc_now():
    return datetime.now(UTC)


def operational_clause():
    """Exactly one role, and that role is operational."""
    role_count = (
        select(func.count()).select_from(UserRole).where(UserRole.user_id == User.id)
    ).scalar_subquery()
    return (role_count == 1) & ~exists(
        select(UserRole.user_id).where(
            UserRole.user_id == User.id, UserRole.role.not_in(OPERATIONAL_ROLES)
        )
    )


async def open_work(database, user_id) -> OpenWork:
    verification = await database.scalar(
        select(func.count())
        .select_from(VerificationAssignment)
        .where(
            VerificationAssignment.assignee_user_id == user_id,
            VerificationAssignment.state.in_(("assigned", "accepted")),
        )
    )
    area = await database.scalar(
        select(func.count())
        .select_from(AreaAssignment)
        .where(AreaAssignment.assignee_id == user_id, AreaAssignment.state == "open")
    )
    reports = await database.scalar(
        select(func.count())
        .select_from(UserReport)
        .where(UserReport.assigned_id == user_id, UserReport.state == "reviewing")
    )
    return OpenWork(verification=verification, area=area, reports=reports)


async def account_view(database, user: User) -> StaffAccount:
    role = await database.scalar(select(UserRole.role).where(UserRole.user_id == user.id))
    factor = await database.get(StaffMfa, user.id)
    invite = await database.get(StaffInvite, user.id)
    moment = utc_now()
    if factor is not None and factor.confirmed_at is not None:
        setup, expires = "complete", None
    elif invite is not None and invite.consumed_at is None and invite.expires_at > moment:
        setup, expires = "invited", invite.expires_at
    else:
        setup, expires = "expired", None
    last = await database.scalar(
        select(func.max(AuthAuditLog.created_at)).where(
            AuthAuditLog.user_id == user.id, AuthAuditLog.action == "login"
        )
    )
    return StaffAccount(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        role=role,
        status=user.status,
        setup=setup,
        invite_expires_at=expires,
        last_sign_in_at=last,
        open_work=await open_work(database, user.id),
        version=user.lifecycle_version,
    )


async def staff_list(database) -> StaffList:
    users = (
        await database.scalars(
            select(User).where(operational_clause()).order_by(User.full_name, User.id).limit(200)
        )
    ).all()
    return StaffList(items=[await account_view(database, user) for user in users])


async def replayed(database, actor_id, request_id) -> StaffAccount | None:
    """A retried request returns the current account instead of acting twice."""
    user_id = await database.scalar(
        select(StaffEvent.user_id).where(
            StaffEvent.actor_id == actor_id, StaffEvent.request_id == request_id
        )
    )
    if user_id is None:
        return None
    return await account_view(database, await database.get(User, user_id))


def record(database, actor, user, request_id, action, reason, role, previous_role=None):
    if user.lifecycle_version >= MAX_VERSION:
        raise HTTPException(409, "This account has changed too often.")
    user.lifecycle_version += 1
    user.updated_at = utc_now()
    database.add(
        StaffEvent(
            actor_id=actor.id,
            user_id=user.id,
            request_id=request_id,
            action=action,
            reason=reason,
            previous_role=previous_role,
            role=role,
            version=user.lifecycle_version,
            created_at=user.updated_at,
        )
    )


async def issue_invite(database, user, choose_password) -> str:
    token = new_session_secret()
    moment = utc_now()
    invite = await database.get(StaffInvite, user.id, with_for_update=True)
    if invite is None:
        invite = StaffInvite(user_id=user.id)
        database.add(invite)
    invite.token_hash = secret_hash(token)
    invite.created_at, invite.expires_at = moment, moment + INVITE_LIFETIME
    invite.consumed_at = None
    invite.choose_password = choose_password
    return token


async def flush(database):
    try:
        await database.flush()
    except IntegrityError as error:  # a concurrent identical request or email
        raise HTTPException(409, "This changed at the same time. Refresh the list.") from error


async def invite(database, actor: User, payload, mailbox, password_limiter) -> StaffAccount:
    if (done := await replayed(database, actor.id, payload.request_id)) is not None:
        return done
    if not synthetic_recipient(payload.email):
        raise HTTPException(
            422, "This local version can only invite example.com, example.net or example.org."
        )
    if await database.scalar(select(User.id).where(User.email == payload.email)):
        raise HTTPException(409, "An account with this email already exists.")
    # No one knows this password; the invitee chooses their own during setup.
    unusable = await to_thread.run_sync(
        PASSWORD_HASHER.hash, secrets.token_urlsafe(32), limiter=password_limiter
    )
    user = User(
        id=uuid.uuid4(),
        full_name=payload.full_name,
        email=payload.email,
        password_hash=unusable,
        status="active",
        lifecycle_version=0,
    )
    database.add(user)
    await flush(database)
    database.add(UserRole(user_id=user.id, role=payload.role))
    token = await issue_invite(database, user, choose_password=True)
    record(database, actor, user, payload.request_id, "invited", "new_staff", payload.role)
    database.add(AuthAuditLog(user_id=user.id, action="staff_invited"))
    await flush(database)
    # A failed local delivery rolls the whole invitation back.
    await mailbox.deliver(user.email, "staff_invite", token)
    return await account_view(database, user)


async def change(database, actor: User, user_id, payload, mailbox) -> StaffAccount:
    if (done := await replayed(database, actor.id, payload.request_id)) is not None:
        return done
    user = await database.scalar(
        select(User).where(User.id == user_id, operational_clause()).with_for_update()
    )
    if user is None or user.id == actor.id:
        raise HTTPException(404, "Staff account not found.")
    if user.lifecycle_version != payload.expected_version:
        raise HTTPException(409, "This account changed. Refresh the list.")
    role = await database.scalar(select(UserRole.role).where(UserRole.user_id == user.id))
    factor = await database.get(StaffMfa, user.id, with_for_update=True)
    complete = factor is not None and factor.confirmed_at is not None
    action, previous = payload.action, None
    if user.status == "closed":
        raise HTTPException(409, "This account is closed.")
    if action == "resend_invite":
        if complete or user.status != "active":
            raise HTTPException(409, "Only an active account that has not finished setup.")
        invite_row = await database.get(StaffInvite, user.id)
        choose = invite_row.choose_password if invite_row is not None else False
        token = await issue_invite(database, user, choose)
        purpose, recorded = ("staff_invite" if choose else "staff_mfa_reset"), "invite_resent"
    elif action == "change_role":
        if payload.role is None or payload.role == role:
            raise HTTPException(422, "Choose a different role.")
        work = await open_work(database, user.id)
        if work.verification or work.area or work.reports:
            raise HTTPException(409, "Reassign or finish this person's open work first.")
        await database.execute(delete(UserRole).where(UserRole.user_id == user.id))
        database.add(UserRole(user_id=user.id, role=payload.role))
        await revoke_account_credentials(database, user)
        previous, role, recorded, purpose = role, payload.role, "role_changed", None
        database.add(AuthAuditLog(user_id=user.id, action="staff_role_changed"))
    elif action == "suspend":
        if user.status != "active":
            raise HTTPException(409, "This account is already suspended.")
        user.status = "suspended"
        await revoke_account_credentials(database, user)
        recorded, purpose = "suspended", None
    elif action == "reactivate":
        if user.status != "suspended":
            raise HTTPException(409, "This account is not suspended.")
        user.status = "active"
        recorded, purpose = "reactivated", None
    else:  # reset_mfa: a lost phone or a suspected compromise
        if user.status != "active" or factor is None:
            raise HTTPException(409, "Only an active account with an authenticator can be reset.")
        await database.execute(delete(MfaBackupCode).where(MfaBackupCode.user_id == user.id))
        await database.delete(factor)
        await revoke_account_credentials(database, user)
        token = await issue_invite(database, user, choose_password=False)
        recorded, purpose = "mfa_reset", "staff_mfa_reset"
        database.add(AuthAuditLog(user_id=user.id, action="mfa_reset"))
    record(database, actor, user, payload.request_id, recorded, payload.reason, role, previous)
    await flush(database)
    if purpose is not None:
        await mailbox.deliver(user.email, purpose, token)
    return await account_view(database, user)


async def events(database, user_id) -> StaffEvents:
    user = await database.scalar(select(User).where(User.id == user_id, operational_clause()))
    if user is None:
        raise HTTPException(404, "Staff account not found.")
    rows = (
        await database.execute(
            select(StaffEvent, User.full_name)
            .join(User, User.id == StaffEvent.actor_id)
            .where(StaffEvent.user_id == user_id)
            .order_by(StaffEvent.version.desc())
            .limit(100)
        )
    ).all()
    return StaffEvents(
        items=[
            StaffEventView(
                action=row.action,
                reason=row.reason,
                previous_role=row.previous_role,
                role=row.role,
                actor_name=name,
                version=row.version,
                created_at=row.created_at,
            )
            for row, name in rows
        ]
    )
