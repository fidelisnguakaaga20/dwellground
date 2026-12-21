"""Staff activity view (decision 225): each contact a renter made about a house, whether
the owner replied, whether a viewing was booked and whether a rental was said to be agreed.

It reads only dates, stages and the house's public kind of facts. Message text, names,
phone numbers and emails are never read here, so the privacy notice's "staff see only
what their job needs" still holds.
"""

from sqlalchemy import distinct, func, or_, select, tuple_

from app.models.enquiry import EnquiryMessage, ListingEnquiry
from app.models.geography import GeographyNode, PropertyLocation
from app.models.property import Property
from app.models.report import RentalOutcome
from app.models.viewing import Viewing
from app.schemas.activity import ActivityItem, ActivityList, ActivityTotals
from app.services.report import label

LIMIT = 200
# Most advanced first: a done viewing outranks a booked one, and so on.
STAGES = {
    "completed": (4, "done"),
    "confirmed": (3, "booked"),
    "requested": (2, "asked"),
    "proposed": (2, "asked"),
    "declined": (1, "did_not_happen"),
    "cancelled": (1, "did_not_happen"),
    "no_show": (1, "did_not_happen"),
}


async def totals(database) -> ActivityTotals:
    contacts = await database.scalar(select(func.count()).select_from(ListingEnquiry))
    replied = await database.scalar(
        select(func.count(distinct(EnquiryMessage.enquiry_id))).where(
            EnquiryMessage.author == "owner"
        )
    )
    booked = await database.scalar(
        select(func.count(distinct(tuple_(Viewing.property_id, Viewing.tenant_id)))).where(
            Viewing.state.in_(("confirmed", "completed"))
        )
    )
    agreed = await database.scalar(
        select(func.count())
        .select_from(RentalOutcome)
        .where(
            or_(
                RentalOutcome.tenant_reported_at.is_not(None),
                RentalOutcome.owner_reported_at.is_not(None),
            ),
            or_(RentalOutcome.review.is_(None), RentalOutcome.review == "confirmed"),
        )
    )
    return ActivityTotals(
        contacts=contacts or 0,
        owner_replied=replied or 0,
        viewings_booked=booked or 0,
        rentals_agreed=agreed or 0,
    )


async def recent(database) -> ActivityList:
    rows = (
        await database.execute(
            select(
                ListingEnquiry.id,
                ListingEnquiry.property_id,
                ListingEnquiry.tenant_id,
                ListingEnquiry.created_at,
                Property.property_type,
                Property.bedrooms,
                GeographyNode.label,
            )
            .join(Property, Property.id == ListingEnquiry.property_id)
            .outerjoin(PropertyLocation, PropertyLocation.property_id == Property.id)
            .outerjoin(GeographyNode, GeographyNode.id == PropertyLocation.node_id)
            .order_by(ListingEnquiry.created_at.desc(), ListingEnquiry.id)
            .limit(LIMIT)
        )
    ).all()
    ids = [row.id for row in rows]
    pairs = {(row.property_id, row.tenant_id) for row in rows}
    replied = set()
    viewings: dict = {}
    outcomes: dict = {}
    if rows:
        replied = set(
            (
                await database.scalars(
                    select(EnquiryMessage.enquiry_id)
                    .where(EnquiryMessage.enquiry_id.in_(ids), EnquiryMessage.author == "owner")
                    .distinct()
                )
            ).all()
        )
        for property_id, tenant_id, state in (
            await database.execute(
                select(Viewing.property_id, Viewing.tenant_id, Viewing.state).where(
                    tuple_(Viewing.property_id, Viewing.tenant_id).in_(pairs)
                )
            )
        ).all():
            stage = STAGES.get(state, (0, "none"))
            key = (property_id, tenant_id)
            if stage[0] > viewings.get(key, (0, "none"))[0]:
                viewings[key] = stage
        for outcome in (
            await database.scalars(
                select(RentalOutcome).where(
                    tuple_(RentalOutcome.property_id, RentalOutcome.tenant_id).in_(pairs)
                )
            )
        ).all():
            outcomes[(outcome.property_id, outcome.tenant_id)] = outcome
    items = [
        ActivityItem(
            enquiry_id=row.id,
            property_id=row.property_id,
            area=row.label,
            property_type=row.property_type,
            bedrooms=row.bedrooms,
            contacted_at=row.created_at,
            owner_replied=row.id in replied,
            viewing=viewings.get((row.property_id, row.tenant_id), (0, "none"))[1],
            rental=label(outcomes.get((row.property_id, row.tenant_id))),
        )
        for row in rows
    ]
    return ActivityList(items=items, totals=await totals(database))
