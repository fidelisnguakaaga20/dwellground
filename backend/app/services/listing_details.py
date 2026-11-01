"""Completeness of owner statements is independent of approval and sharing access."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.listing_details import AMENITIES, ListingDetails, ListingDetailsEvent
from app.models.property import Property
from app.schemas.listing_details import DetailsDetail, DetailsFields

CHOICES = ("share_phone", "share_whatsapp", "share_viewing_address")


def issues(record: ListingDetails | None) -> list[str]:
    result = []
    if record is None or any(getattr(record, name) == "unknown" for name in AMENITIES):
        result.append(
            "Answer each amenity with present or absent; unknown answers remain incomplete."
        )
    if record is None or any(getattr(record, name) is None for name in CHOICES):
        result.append("Record each sharing choice explicitly. Choosing no is a complete answer.")
    return result


def detail(parent: Property, record: ListingDetails | None) -> DetailsDetail:
    values = {
        name: getattr(record, name)
        if record is not None
        else "unknown"
        if name in AMENITIES
        else None
        for name in DetailsFields.model_fields
    }
    missing = issues(record)
    return DetailsDetail(
        **values,
        property_id=parent.id,
        version=record.version if record else 0,
        property_version=parent.version,
        updated_at=record.updated_at if record else None,
        can_update=parent.state == "draft",
        complete=not missing,
        issues=missing,
    )


def record_event(
    database: AsyncSession, parent: Property, record: ListingDetails, user: User
) -> None:
    database.add(
        ListingDetailsEvent(
            property_id=parent.id,
            actor_user_id=user.id,
            version=record.version,
            property_version=parent.version,
            created_at=record.updated_at,
        )
    )
