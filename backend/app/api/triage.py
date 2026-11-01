"""MFA administrator triage; no approval, evidence or private contact/address routes."""

import uuid

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import exists, select

from app.models.auth import User
from app.models.property import Property
from app.models.rental import RentalOffer
from app.models.review import ListingReview
from app.models.triage import ReviewChangeRequest
from app.schemas.review import RejectionInput, RejectionSummary
from app.schemas.triage import Candidate, CandidatePage, CorrectionInput, TriageDetail
from app.services import rejection, triage
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(prefix="/auth/admin/listing-reviews", tags=["preliminary listing triage"])


@router.get("", response_model=CandidatePage)
async def candidates(
    request: Request, page: int = Query(1, ge=1, le=10000), page_size: int = Query(20, ge=1, le=100)
):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(
            await lookup_session(request, database), "listing_review:triage"
        )
        rows = (
            await database.execute(
                select(ListingReview.property_id, ListingReview.version, ListingReview.submitted_at)
                .join(Property, Property.id == ListingReview.property_id)
                .join(User, User.id == Property.owner_id)
                .join(RentalOffer, RentalOffer.id == ListingReview.offer_id)
                .where(
                    triage.eligible_owner(),
                    User.id != context.user.id,
                    Property.state == "draft",
                    RentalOffer.state == "draft",
                    RentalOffer.property_id == Property.id,
                    ListingReview.state == "submitted",
                    ~exists(
                        select(ReviewChangeRequest.id).where(
                            ReviewChangeRequest.property_id == Property.id,
                            ReviewChangeRequest.review_version == ListingReview.version,
                        )
                    ),
                )
                .order_by(ListingReview.submitted_at.desc(), ListingReview.property_id)
                .offset((page - 1) * page_size)
                .limit(page_size + 1)
            )
        ).all()
        return CandidatePage(
            items=[
                Candidate(
                    property_id=row.property_id,
                    review_version=row.version,
                    submitted_at=row.submitted_at,
                )
                for row in rows[:page_size]
            ],
            page=page,
            page_size=page_size,
            has_more=len(rows) > page_size,
        )


@router.get("/{property_id}", response_model=TriageDetail)
async def read_candidate(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await lookup_session(request, database), "listing_review:triage")
        owner, parent = await triage.target(database, actor.user, property_id)
        return await triage.view(database, owner, parent, request.app.state.settings.media_scanner)


@router.post("/{property_id}/reject", response_model=RejectionSummary)
async def reject_candidate(property_id: uuid.UUID, payload: RejectionInput, request: Request):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(
            await require_csrf(request, database), "listing_review:triage"
        ).user.id
    await enforce_limits(
        factory,
        [
            (
                "listing-triage-actor",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )
    async with factory() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "listing_review:triage")
        owner, parent = await triage.target(database, actor.user, property_id)
        current = await triage.view(
            database, owner, parent, request.app.state.settings.media_scanner
        )
        if (
            payload.expected_version != current.review_version
            or payload.expected_context != current.context_digest
            or not current.can_reject
        ):
            raise HTTPException(
                409, "This request changed, expired or was already handled. Reload current checks."
            )
        return await rejection.reject(database, actor.user, current, payload.reason)


@router.post("/{property_id}/request-changes", response_model=TriageDetail)
async def request_changes(property_id: uuid.UUID, payload: CorrectionInput, request: Request):
    # Release the identity connection before the separate durable quota transaction.
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(
            await require_csrf(request, database), "listing_review:triage"
        ).user.id
    await enforce_limits(
        factory,
        [
            (
                "listing-triage-actor",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )
    async with factory() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), "listing_review:triage")
        owner, parent = await triage.target(database, actor.user, property_id)
        current = await triage.view(
            database, owner, parent, request.app.state.settings.media_scanner
        )
        if (
            payload.expected_version != current.review_version
            or payload.expected_context != current.context_digest
            or not current.can_request_changes
        ):
            raise HTTPException(
                409, "This request changed, expired or was already handled. Reload current checks."
            )
        triage.record_change(database, actor.user, current, payload.reasons)
        await database.flush()
        return await triage.view(database, owner, parent, request.app.state.settings.media_scanner)
