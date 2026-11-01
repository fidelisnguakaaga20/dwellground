"""Administrator-only preliminary triage of active ordinary landlords' requests."""

import uuid

from fastapi import HTTPException
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import permissions_for
from app.models.auth import User, UserRole
from app.models.listing_details import ListingDetails
from app.models.property import Property
from app.models.review import ListingReview
from app.models.triage import ReviewChangeRequest
from app.schemas.listing_details import DetailsFields
from app.schemas.triage import TriageDetail, TriageFacts
from app.services import review
from app.services.lifecycle import ordinary_account_clause
from app.services.listing_details import detail as details_view
from app.services.rental import detail as rental_view
from app.services.review_feedback import reason_mask, reason_options


def eligible_owner():
    return (
        (User.status == "active")
        & ordinary_account_clause()
        & exists(
            select(UserRole.user_id).where(UserRole.user_id == User.id, UserRole.role == "landlord")
        )
    )


async def target(database: AsyncSession, actor: User, property_id: uuid.UUID):
    # Filter excluded staff/founder targets before attempting their user locks.
    owner = await database.scalar(
        select(User)
        .join(Property, Property.owner_id == User.id)
        .where(Property.id == property_id, eligible_owner(), User.id != actor.id)
        .with_for_update(of=User)
    )
    if owner is None:
        raise HTTPException(404, "Review candidate not found.")
    roles = list(
        (await database.scalars(select(UserRole.role).where(UserRole.user_id == owner.id))).all()
    )
    if owner.status != "active" or "properties:own" not in permissions_for(roles):
        raise HTTPException(404, "Review candidate not found.")
    parent = await database.scalar(
        select(Property)
        .where(Property.id == property_id, Property.owner_id == owner.id, Property.state == "draft")
        .with_for_update()
    )
    if parent is None:
        raise HTTPException(404, "Review candidate not found.")
    record = await database.get(ListingReview, parent.id, with_for_update=True)
    if record is None or record.state != "submitted":
        raise HTTPException(404, "Review candidate not found.")
    return owner, parent


async def view(database: AsyncSession, owner: User, parent: Property, scanner: str) -> TriageDetail:
    from app.services.rejection import reason_options as rejection_options

    context = await review.load(database, owner, parent, scanner)
    current = context.response
    offer = await rental_view(database, context.offer) if context.offer is not None else None
    details = details_view(parent, await database.get(ListingDetails, parent.id))
    return TriageDetail(
        property_id=parent.id,
        review_version=current.version,
        context_digest=current.context_digest,
        effective_state=current.effective_state,
        can_request_changes=current.effective_state == "submitted" and current.ready_for_submission,
        can_reject=current.effective_state == "submitted" and current.ready_for_submission,
        rejection_reason_options=rejection_options(),
        server_time=current.server_time,
        availability_expires_at=current.availability_expires_at,
        submission_checks=current.submission_checks,
        publication_checks=current.publication_checks,
        change_request=current.change_request,
        reason_options=reason_options(),
        facts=TriageFacts(
            property_type=parent.property_type,
            bedrooms=parent.bedrooms,
            bathrooms=parent.bathrooms,
            furnishing=parent.furnishing,
            rent_amount_kobo=offer.rent_amount_kobo if offer else None,
            rent_period=offer.rent_period if offer else None,
            upfront_periods=offer.upfront_periods if offer else None,
            available_from=offer.available_from if offer else None,
            costs=offer.costs if offer else None,
            amenities_and_choices=DetailsFields(
                **details.model_dump(include=set(DetailsFields.model_fields))
            ),
        ),
    )


def record_change(
    database: AsyncSession, actor: User, current: TriageDetail, codes: list[str]
) -> None:
    now = review.utc_now()
    if current.availability_expires_at is None or now >= current.availability_expires_at:
        raise HTTPException(409, "Availability expired. Reload current checks.")
    database.add(
        ReviewChangeRequest(
            property_id=current.property_id,
            review_version=current.review_version,
            actor_user_id=actor.id,
            context_digest=current.context_digest,
            reason_mask=reason_mask(codes),
            created_at=now,
        )
    )
