"""Preliminary staff scheduling only; no evidence, findings or approval endpoints."""

import uuid

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import select

from app.core.permissions import permissions_for
from app.models.assignment import VerificationAssignment
from app.models.auth import User
from app.models.property import Property
from app.models.review import ListingReview
from app.schemas.assignment import (
    AssignmentCreate,
    AssignmentDetail,
    AssignmentMutation,
    AssignmentPage,
    AssignmentReference,
    AssignmentResponse,
    VerifierPage,
    VerifierReference,
)
from app.services import assignment, triage
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(
    prefix="/auth/verification-assignments", tags=["preliminary verification assignments"]
)


def reader(context):
    administrator = bool(context and "verification:assign" in permissions_for(context.roles))
    return require_permission(
        context, "verification:assign" if administrator else "verification:respond"
    ), administrator


async def quota(request, permission):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(await require_csrf(request, database), permission).user.id
    await enforce_limits(
        factory,
        [
            (
                "verification-assignment-actor",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )


@router.get("/verifiers", response_model=VerifierPage)
async def verifiers(
    request: Request, page: int = Query(1, ge=1, le=10000), page_size: int = Query(20, ge=1, le=100)
):
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await lookup_session(request, database), "verification:assign")
        rows = list(
            (
                await database.scalars(
                    select(User.id)
                    .where(User.id != actor.user.id, assignment.eligible_verifier())
                    .order_by(User.id)
                    .offset((page - 1) * page_size)
                    .limit(page_size + 1)
                )
            ).all()
        )
        return VerifierPage(
            items=[VerifierReference(id=value) for value in rows[:page_size]],
            page=page,
            has_more=len(rows) > page_size,
        )


@router.get("", response_model=AssignmentPage)
async def queue(
    request: Request, page: int = Query(1, ge=1, le=10000), page_size: int = Query(20, ge=1, le=100)
):
    async with session_factory(request)() as database, database.begin():
        actor, administrator = reader(await lookup_session(request, database))
        if not administrator:
            await assignment.ensure_verifier(database, actor.user)
        query = (
            select(VerificationAssignment)
            .join(Property, Property.id == VerificationAssignment.property_id)
            .join(User, User.id == Property.owner_id)
            .join(ListingReview, ListingReview.property_id == Property.id)
            .where(
                triage.eligible_owner(),
                User.id != actor.user.id,
                Property.state == "draft",
                ListingReview.state == "submitted",
            )
        )
        if not administrator:
            query = query.where(VerificationAssignment.assignee_user_id == actor.user.id)
        rows = list(
            (
                await database.scalars(
                    query.order_by(
                        VerificationAssignment.updated_at.desc(), VerificationAssignment.property_id
                    )
                    .offset((page - 1) * page_size)
                    .limit(page_size + 1)
                )
            ).all()
        )
        return AssignmentPage(
            items=[
                AssignmentReference(
                    property_id=row.property_id,
                    version=row.version,
                    review_version=row.review_version,
                    updated_at=row.updated_at,
                )
                for row in rows[:page_size]
            ],
            page=page,
            has_more=len(rows) > page_size,
            can_assign=administrator,
        )


@router.get("/{property_id}", response_model=AssignmentDetail)
async def detail(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        actor, administrator = reader(await lookup_session(request, database))
        return (
            await assignment.load(
                database,
                actor.user,
                property_id,
                request.app.state.settings.media_scanner,
                administrator,
            )
        )[0]


@router.post("/{property_id}/assign", response_model=AssignmentDetail)
async def assign(property_id: uuid.UUID, payload: AssignmentCreate, request: Request):
    await quota(request, "verification:assign")
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "verification:assign")
        verifier = await assignment.lock_verifier(database, actor.user, payload.assignee_id)
        current, record = await assignment.load(
            database, actor.user, property_id, request.app.state.settings.media_scanner, True
        )
        assignment.check_expected(payload, current)
        if not current.can_assign:
            raise HTTPException(
                409, "This request is stale or has active work. Reload current assignment."
            )
        now = assignment.check_deadline(current)
        if payload.due_at <= now or payload.due_at > current.availability_expires_at:
            raise HTTPException(422, "Choose a future due date no later than availability expiry.")
        if record is None:
            record = VerificationAssignment(property_id=property_id, version=1)
            database.add(record)
        else:
            record.version += 1
        record.review_version = current.review_version
        record.context_digest = current.context_digest
        record.assignee_user_id = verifier.id
        record.assigned_by_user_id = actor.user.id
        record.state = "assigned"
        record.due_at = payload.due_at
        record.updated_at = now
        await database.flush()
        assignment.record_event(database, record, actor.user)
        await database.flush()
        return (
            await assignment.load(
                database, actor.user, property_id, request.app.state.settings.media_scanner, True
            )
        )[0]


@router.post("/{property_id}/respond", response_model=AssignmentDetail)
async def respond(property_id: uuid.UUID, payload: AssignmentResponse, request: Request):
    await quota(request, "verification:respond")
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "verification:respond")
        current, record = await assignment.load(
            database, actor.user, property_id, request.app.state.settings.media_scanner, False
        )
        assignment.check_expected(payload, current)
        if not current.can_respond:
            raise HTTPException(
                409, "This assignment is stale or was handled. Reload current assignment."
            )
        record.updated_at = assignment.check_deadline(current, enforce_due=True)
        record.version += 1
        record.state = payload.action
        assignment.record_event(database, record, actor.user, payload.reason)
        await database.flush()
        return (
            await assignment.load(
                database, actor.user, property_id, request.app.state.settings.media_scanner, False
            )
        )[0]


@router.post("/{property_id}/cancel", response_model=AssignmentDetail)
async def cancel(property_id: uuid.UUID, payload: AssignmentMutation, request: Request):
    await quota(request, "verification:assign")
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "verification:assign")
        current, _ = await assignment.load(
            database, actor.user, property_id, request.app.state.settings.media_scanner, True
        )
        assignment.check_expected(payload, current)
        if not current.can_cancel:
            raise HTTPException(
                409, "This assignment is already handled. Reload current assignment."
            )
        await assignment.cancel_lifecycle(database, property_id, actor.user, "administrator")
        await database.flush()
        return (
            await assignment.load(
                database, actor.user, property_id, request.app.state.settings.media_scanner, True
            )
        )[0]
