"""Owner preliminary submission only: no staff access, approval or publication."""

import uuid

from fastapi import APIRouter, HTTPException, Request

from app.models.review import ListingReview
from app.schemas.review import ReviewDetail, ReviewMutation
from app.services import assignment, review
from app.services.auth import lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import owned, write_limits

router = APIRouter(prefix="/landlord/properties", tags=["private owner review requests"])


@router.get("/{property_id}/review", response_model=ReviewDetail)
async def read_review(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        return (
            await review.load(
                database, context.user, parent, request.app.state.settings.media_scanner
            )
        ).response


async def mutate(property_id: uuid.UUID, payload: ReviewMutation, request: Request, submit: bool):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        current = await review.load(
            database, context.user, parent, request.app.state.settings.media_scanner
        )
        response, record = current.response, current.record
        if (
            payload.expected_version != response.version
            or payload.expected_context != response.context_digest
        ):
            raise HTTPException(
                409, "The draft or review context changed. Reload the review checklist."
            )
        if not (response.can_submit if submit else response.can_withdraw):
            raise HTTPException(
                409, "This review action is unavailable. Reload and check the requirements."
            )
        now = review.utc_now()
        if submit:
            if record is None:
                record = ListingReview(property_id=parent.id, version=1)
                database.add(record)
            else:
                record.version += 1
            record.offer_id = current.offer.id
            record.state = "submitted"
            record.property_version = parent.version
            record.offer_version = current.offer.version
            record.availability_version = current.availability.version
            record.context_digest = response.context_digest
            record.submitted_at = now
        else:
            record.state = "draft"
            record.version += 1
        record.updated_at = now
        await database.flush()
        review.record_event(database, record, context.user, "submitted" if submit else "withdrawn")
        if not submit:
            await assignment.cancel_lifecycle(database, parent.id, context.user, "review_withdrawn")
        await database.flush()
        return (
            await review.load(
                database, context.user, parent, request.app.state.settings.media_scanner
            )
        ).response


@router.post("/{property_id}/review/submit", response_model=ReviewDetail)
async def submit_review(property_id: uuid.UUID, payload: ReviewMutation, request: Request):
    return await mutate(property_id, payload, request, True)


@router.post("/{property_id}/review/withdraw", response_model=ReviewDetail)
async def withdraw_review(property_id: uuid.UUID, payload: ReviewMutation, request: Request):
    return await mutate(property_id, payload, request, False)
