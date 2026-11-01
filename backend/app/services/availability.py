"""Version-bound availability; evaluated on reads without a worker or publication grant."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.availability import AvailabilityEvent, RentalAvailability
from app.models.property import Property
from app.models.rental import RentalOffer
from app.schemas.availability import AvailabilityDetail


def utc_now() -> datetime:
    return datetime.now(UTC)


async def current_offer(database: AsyncSession, property_record: Property) -> RentalOffer | None:
    query = select(RentalOffer).where(RentalOffer.property_id == property_record.id)
    if property_record.state != "archived":
        query = query.where(RentalOffer.state == "draft")
    return await database.scalar(
        query.order_by(RentalOffer.created_at.desc(), RentalOffer.id).limit(1).with_for_update()
    )


def detail(
    property_record: Property,
    offer: RentalOffer | None,
    declaration: RentalAvailability | None,
    now: datetime,
) -> AvailabilityDetail:
    state = declaration.state if declaration is not None else "unknown"
    effective = state
    reason = "not_available"
    can_update = property_record.state == "draft" and offer is not None and offer.state == "draft"
    if not can_update and property_record.state == "archived":
        effective, reason = "withdrawn", "archived"
    elif declaration is None:
        effective, reason = "unknown", "not_confirmed"
    elif state == "available":
        if (
            not can_update
            or declaration.property_version != property_record.version
            or declaration.offer_version != offer.version
        ):
            effective, reason = "unknown", "changed"
        elif (
            declaration.expires_at is None
            or now >= declaration.expires_at
            or now < declaration.declared_at
        ):
            effective, reason = "unknown", "expired"
        else:
            reason = "current"
    return AvailabilityDetail(
        property_id=property_record.id,
        offer_id=offer.id if offer is not None else None,
        property_version=property_record.version,
        offer_version=offer.version if offer is not None else None,
        version=declaration.version if declaration is not None else 0,
        state=state,
        effective_state=effective,
        fresh=reason == "current",
        reason=reason,
        declared_at=declaration.declared_at if declaration is not None else None,
        expires_at=declaration.expires_at if declaration is not None else None,
        server_time=now,
        can_update=can_update,
    )


def record_event(database: AsyncSession, declaration: RentalAvailability, user: User, action: str):
    database.add(
        AvailabilityEvent(
            offer_id=declaration.offer_id,
            actor_user_id=user.id,
            action=action,
            **{
                name: getattr(declaration, name)
                for name in (
                    "state",
                    "version",
                    "property_version",
                    "offer_version",
                    "declared_at",
                    "expires_at",
                )
            },
        )
    )


async def withdraw(
    database: AsyncSession, property_record: Property, offer: RentalOffer, user: User
) -> None:
    declaration = await database.scalar(
        select(RentalAvailability).where(RentalAvailability.offer_id == offer.id).with_for_update()
    )
    if declaration is not None:
        declaration.state = "withdrawn"
        declaration.version += 1
        declaration.property_version = property_record.version
        declaration.offer_version = offer.version
        declaration.declared_at = utc_now()
        declaration.expires_at = None
        record_event(database, declaration, user, "archived")
