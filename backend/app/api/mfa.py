"""Staff MFA enrollment and read-only permission/audit boundaries."""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
from anyio import to_thread
from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import exists, select, update

from app.core.auth_security import PASSWORD_HASHER, password_matches, secret_hash
from app.core.mfa_security import accepted_counter, cipher, decrypt_secret
from app.core.permissions import is_staff, permissions_for
from app.models.auth import AuthAuditLog, AuthSession, StaffInvite, StaffMfa, User, UserRole
from app.schemas.auth import RegistrationInput
from app.schemas.mfa import (
    AuditItem,
    AuditPage,
    EnrollmentConfirm,
    EnrollmentResult,
    EnrollmentSetup,
    EnrollmentStart,
    SecurityStatus,
)
from app.services.auth import (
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
from app.services.mfa import create_backup_codes, require_permission

router = APIRouter(prefix="/auth", tags=["staff security"])
SETUP_ERROR = "Staff setup could not be completed. Check your invitation and credentials."


@router.post("/mfa/enrollment/start", response_model=EnrollmentSetup)
async def start_setup(payload: EnrollmentStart, request: Request) -> EnrollmentSetup:
    encryption = cipher(request.app.state.settings)
    factory = session_factory(request)
    settings = request.app.state.settings
    await enforce_limits(
        factory,
        [
            ("mfa-setup-ip", source_address(request), settings.auth_mfa_enroll_ip_limit, 900),
            ("mfa-setup-account", payload.email, settings.auth_mfa_enroll_account_limit, 900),
        ],
    )
    async with factory() as database, database.begin():
        context = await require_csrf(request, database)
        if context.user is not None:
            raise HTTPException(409, "Sign out before starting staff setup.")
        user = await database.scalar(
            select(User).where(User.email == payload.email).with_for_update()
        )
        invite = await database.get(StaffInvite, user.id) if user is not None else None
        # An in-app invitation (F28) has no password yet: the invitee chooses it here,
        # proven by the emailed single-use token checked below.
        choosing = invite is not None and invite.choose_password
        weak = None
        if choosing:
            try:
                RegistrationInput.registration_password(payload.password)
            except ValueError as error:
                weak = str(error)  # reported only after the token proves the invitation
            chosen = await to_thread.run_sync(
                PASSWORD_HASHER.hash,
                payload.password.get_secret_value(),
                limiter=request.app.state.password_limiter,
            )
            matches = True
        else:
            encoded = (
                user.password_hash if user is not None else request.app.state.dummy_password_hash
            )
            matches = await to_thread.run_sync(
                password_matches,
                encoded,
                payload.password.get_secret_value(),
                limiter=request.app.state.password_limiter,
            )
        roles = await roles_for(database, user) if user is not None else []
        factor = await database.get(StaffMfa, user.id) if user is not None else None
        now = datetime.now(UTC)
        if (
            not matches
            or user is None
            or user.status != "active"
            or not is_staff(roles)
            or invite is None
            or invite.consumed_at is not None
            or invite.expires_at <= now
            or invite.token_hash != secret_hash(payload.bootstrap_token.get_secret_value())
            or (factor is not None and factor.confirmed_at is not None)
        ):
            raise HTTPException(401, SETUP_ERROR)
        if weak is not None:
            raise HTTPException(422, weak)
        if choosing:
            user.password_hash = chosen
            user.email_verified_at = user.email_verified_at or now
            user.updated_at = now
            invite.choose_password = False
        secret = pyotp.random_base32()
        enrollment_id = uuid.uuid4()
        if factor is None:
            factor = StaffMfa(user_id=user.id)
            database.add(factor)
        factor.secret_ciphertext = encryption.encrypt(secret.encode("ascii")).decode("ascii")
        factor.enrollment_id = enrollment_id
        factor.setup_session_id = context.record.id
        factor.enrollment_expires_at = now + timedelta(minutes=15)
        factor.setup_attempts = 0
        factor.last_counter = None
        database.add(AuthAuditLog(user_id=user.id, action="mfa_setup_started"))
        return EnrollmentSetup(
            enrollment_id=enrollment_id,
            secret=secret,
            provisioning_uri=pyotp.TOTP(secret).provisioning_uri(
                name=user.email, issuer_name="DWELLGROUND local"
            ),
            expires_at=factor.enrollment_expires_at,
        )


@router.post("/mfa/enrollment/confirm", response_model=EnrollmentResult)
async def confirm_setup(
    payload: EnrollmentConfirm, request: Request, response: Response
) -> EnrollmentResult:
    factory = session_factory(request)
    await enforce_limits(
        factory,
        [
            (
                "mfa-confirm-ip",
                source_address(request),
                request.app.state.settings.auth_mfa_confirm_ip_limit,
                900,
            )
        ],
    )
    result = None
    session_secret = None
    async with factory() as database, database.begin():
        context = await require_csrf(request, database)
        if context.user is not None:
            raise HTTPException(409, "Sign out before completing staff setup.")
        candidate = await database.scalar(
            select(StaffMfa.user_id).where(
                StaffMfa.enrollment_id == payload.enrollment_id,
                StaffMfa.setup_session_id == context.record.id,
            )
        )
        if candidate is not None:
            user = await database.scalar(select(User).where(User.id == candidate).with_for_update())
            roles = await roles_for(database, user)
            factor = await database.scalar(
                select(StaffMfa).where(StaffMfa.user_id == candidate).with_for_update()
            )
            invite = await database.get(StaffInvite, candidate)
            now = datetime.now(UTC)
            if (
                user.status == "active"
                and is_staff(roles)
                and factor.enrollment_id == payload.enrollment_id
                and factor.setup_session_id == context.record.id
                and factor.confirmed_at is None
                and factor.enrollment_expires_at > now
                and factor.setup_attempts < 5
                and invite is not None
                and invite.consumed_at is None
                and invite.expires_at > now
            ):
                factor.setup_attempts += 1
                secret = decrypt_secret(request.app.state.settings, factor.secret_ciphertext)
                counter = accepted_counter(secret, payload.code.get_secret_value(), None)
                if counter is not None:
                    factor.confirmed_at = now
                    factor.last_counter = counter
                    factor.setup_session_id = None
                    invite.consumed_at = now
                    backup_codes = create_backup_codes(database, user)
                    await database.execute(
                        update(AuthSession)
                        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
                        .values(revoked_at=now)
                    )
                    context.record.revoked_at = now
                    session_secret = create_session(
                        database, user, roles=roles, mfa_authenticated=True
                    )
                    database.add(AuthAuditLog(user_id=user.id, action="mfa_enrolled"))
                    database.add(AuthAuditLog(user_id=user.id, action="login"))
                    result = EnrollmentResult(
                        account=public_user(user, roles), backup_codes=backup_codes
                    )
    if result is None:
        raise HTTPException(
            400, "This setup or code is invalid or expired. Restart setup if needed."
        )
    set_session_cookie(response, request.app.state.settings, session_secret)
    return result


@router.get("/security", response_model=SecurityStatus)
async def security(request: Request) -> SecurityStatus:
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "account:own")
        return SecurityStatus(
            roles=context.roles,
            permissions=sorted(permissions_for(context.roles)),
            staff_mfa=is_staff(context.roles),
        )


@router.get("/security/audit", response_model=AuditPage)
async def audit(
    request: Request,
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
) -> AuditPage:
    async with session_factory(request)() as database, database.begin():
        require_permission(await lookup_session(request, database), "auth_audit:read")
        # Auth audit access is not founder-private access. Exclude founder actors
        # and never expose email, factor secrets, passwords, codes or free text.
        founder = exists(
            select(UserRole.user_id).where(
                UserRole.user_id == AuthAuditLog.user_id, UserRole.role == "founder_private"
            )
        )
        rows = (
            await database.scalars(
                select(AuthAuditLog)
                .where(~founder)
                .order_by(AuthAuditLog.created_at.desc(), AuthAuditLog.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return AuditPage(
            items=[
                AuditItem(
                    id=row.id, user_id=row.user_id, action=row.action, created_at=row.created_at
                )
                for row in rows
            ],
            page=page,
            page_size=page_size,
        )
