"""Ordinary landlord activation and owner-only physical-unit draft operations."""

import uuid
from datetime import UTC, datetime

from anyio import to_thread
from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import func, select

from app.core.auth_security import password_matches
from app.models.auth import UserRole
from app.models.property import LandlordActivation, Property, PropertyEvent
from app.schemas.auth import CurrentUser
from app.schemas.property import (
    DraftArchive,
    DraftCreate,
    DraftDetail,
    DraftEvent,
    DraftEventPage,
    DraftPage,
    DraftSummary,
    DraftUpdate,
    LandlordEnrollment,
)
from app.services.auth import (
    create_session,
    enforce_limits,
    lookup_session,
    public_user,
    require_csrf,
    session_factory,
    set_session_cookie,
    source_address,
)
from app.services.lifecycle import require_ordinary, revoke_account_credentials
from app.services.mfa import require_permission
from app.services.property import (
    archive,
    check_version,
    creation_digest,
    detail,
    event,
    mutation_identity,
    owned,
    write_limits,
)

enrollment_router = APIRouter(prefix="/auth", tags=["landlord onboarding"])
router = APIRouter(prefix="/landlord/properties", tags=["private property drafts"])


@enrollment_router.post("/landlord-enrollment", response_model=CurrentUser)
async def enroll(payload: LandlordEnrollment, request: Request, response: Response):
    user_id = await mutation_identity(request, "account:own")
    settings = request.app.state.settings
    factory = session_factory(request)
    await enforce_limits(
        factory,
        [
            ("landlord-enroll-account", str(user_id), settings.landlord_enroll_account_limit, 900),
            ("landlord-enroll-ip", source_address(request), settings.landlord_enroll_ip_limit, 900),
        ],
    )
    async with factory() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "account:own")
        require_ordinary(context.roles)
        if context.user.email_verified_at is None:
            raise HTTPException(403, "Verify your email before enabling landlord capability.")
        if "landlord" in context.roles:
            raise HTTPException(409, "Landlord capability is already enabled.")
        matches = await to_thread.run_sync(
            password_matches,
            context.user.password_hash,
            payload.password.get_secret_value(),
            limiter=request.app.state.password_limiter,
        )
        if not matches:
            raise HTTPException(400, "The current password is incorrect.")
        database.add(UserRole(user_id=user_id, role="landlord"))
        database.add(LandlordActivation(user_id=user_id))
        context.user.updated_at = datetime.now(UTC)
        await revoke_account_credentials(database, context.user)
        roles = sorted([*context.roles, "landlord"])
        secret = create_session(database, context.user, roles=roles)
        result = public_user(context.user, roles)
    set_session_cookie(response, settings, secret)
    return result


@router.get("", response_model=DraftPage)
async def list_drafts(
    request: Request,
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=100),
):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        rows = (
            await database.scalars(
                select(Property)
                .where(Property.owner_id == context.user.id)
                .order_by(Property.created_at.desc(), Property.id)
                .offset((page - 1) * page_size)
                .limit(page_size + 1)
            )
        ).all()
        return DraftPage(
            items=[
                DraftSummary(
                    id=r.id,
                    label=r.label,
                    state=r.state,
                    version=r.version,
                    updated_at=r.updated_at,
                )
                for r in rows[:page_size]
            ],
            page=page,
            page_size=page_size,
            has_more=len(rows) > page_size,
        )


@router.post("", response_model=DraftDetail)
async def create(payload: DraftCreate, request: Request):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        values = payload.model_dump(exclude={"request_id"})
        digest = creation_digest(values)
        previous = await database.scalar(
            select(Property).where(
                Property.owner_id == context.user.id,
                Property.request_id == payload.request_id,
            )
        )
        if previous is not None:
            if previous.creation_digest != digest:
                raise HTTPException(409, "This request ID was already used for a different draft.")
            return detail(previous)
        count = await database.scalar(
            select(func.count())
            .select_from(Property)
            .where(
                Property.owner_id == context.user.id,
            )
        )
        if count >= request.app.state.settings.property_record_limit:
            raise HTTPException(409, "The local property record limit has been reached.")
        record = Property(
            owner_id=context.user.id,
            request_id=payload.request_id,
            creation_digest=digest,
            **values,
        )
        database.add(record)
        await database.flush()
        event(database, record, context.user, "created")
        return detail(record)


@router.get("/{property_id}", response_model=DraftDetail)
async def read(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        return detail(await owned(database, context.user, property_id))


@router.post("/{property_id}", response_model=DraftDetail)
async def replace(property_id: uuid.UUID, payload: DraftUpdate, request: Request):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        record = await owned(database, context.user, property_id)
        check_version(record, payload.expected_version)
        for name, value in payload.model_dump(exclude={"expected_version"}).items():
            setattr(record, name, value)
        record.version += 1
        record.updated_at = datetime.now(UTC)
        event(database, record, context.user, "updated")
        return detail(record)


@router.post("/{property_id}/archive", response_model=DraftDetail)
async def archive_draft(property_id: uuid.UUID, payload: DraftArchive, request: Request):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        record = await owned(database, context.user, property_id)
        check_version(record, payload.expected_version)
        await archive(database, record, context.user)
        return detail(record)


@router.get("/{property_id}/events", response_model=DraftEventPage)
async def history(
    property_id: uuid.UUID,
    request: Request,
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=100),
):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        await owned(database, context.user, property_id)
        rows = (
            await database.scalars(
                select(PropertyEvent)
                .where(PropertyEvent.property_id == property_id)
                .order_by(PropertyEvent.version.desc())
                .offset((page - 1) * page_size)
                .limit(page_size + 1)
            )
        ).all()
        return DraftEventPage(
            items=[
                DraftEvent(id=r.id, action=r.action, version=r.version, created_at=r.created_at)
                for r in rows[:page_size]
            ],
            page=page,
            page_size=page_size,
            has_more=len(rows) > page_size,
        )
