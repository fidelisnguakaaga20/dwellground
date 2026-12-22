"""New-house alerts (decision 228).

A renter keeps up to three alerts, each an optional area, type and top yearly rent. Each
lasts 90 days. When a house that matches is listed, the notice worker sends one notice with
a link to that house page; one house reaches a person once, however many alerts match.
Expired alerts are deleted by the same worker. The owner never learns who has an alert.
"""

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, delete, or_, select

from app.models.auth import User
from app.models.geography import GeographyNode
from app.models.house_alert import HouseAlert
from app.models.property import Property
from app.models.public_index import PublicListingRow
from app.schemas.house_alert import HouseAlertList, HouseAlertView
from app.services import area_observation as areas
from app.services import notice

LIMIT = 3
LIFETIME = timedelta(days=90)
# Only houses listed this recently can trigger an alert, which bounds each run.
FRESH = timedelta(days=3)
MATCHES_PER_ALERT = 20


def now():
    return datetime.now(UTC)


async def mine(database, user) -> HouseAlertList:
    rows = (
        await database.execute(
            select(HouseAlert, GeographyNode.label)
            .outerjoin(GeographyNode, GeographyNode.id == HouseAlert.area_id)
            .where(HouseAlert.user_id == user.id, HouseAlert.expires_at > now())
            .order_by(HouseAlert.created_at, HouseAlert.id)
        )
    ).all()
    return HouseAlertList(
        items=[
            HouseAlertView(
                id=row.id,
                area_id=row.area_id,
                area=label,
                property_type=row.property_type,
                max_annual_rent_kobo=row.max_annual_rent_kobo,
                created_at=row.created_at,
                expires_at=row.expires_at,
            )
            for row, label in rows
        ],
        limit=LIMIT,
    )


async def create(database, user, payload) -> HouseAlertList:
    # Lock the account row so two quick requests cannot both pass the limit.
    await database.execute(select(User.id).where(User.id == user.id).with_for_update())
    moment = now()
    active = (
        await database.scalars(
            select(HouseAlert.id).where(
                HouseAlert.user_id == user.id, HouseAlert.expires_at > moment
            )
        )
    ).all()
    if len(active) >= LIMIT:
        raise HTTPException(409, f"You can keep {LIMIT} alerts. Remove one to add another.")
    if payload.area_id is not None:
        decision = await areas.public_decision(database)
        if decision is None or payload.area_id not in decision.neighborhood_ids:
            raise HTTPException(422, "DWELLGROUND is not open in this area yet.")
    database.add(
        HouseAlert(
            user_id=user.id,
            area_id=payload.area_id,
            property_type=payload.property_type,
            max_annual_rent_kobo=(
                payload.max_annual_rent * 100 if payload.max_annual_rent is not None else None
            ),
            created_at=moment,
            expires_at=moment + LIFETIME,
        )
    )
    await database.flush()
    return await mine(database, user)


async def remove(database, user, alert_id) -> HouseAlertList:
    row = await database.get(HouseAlert, alert_id, with_for_update=True)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Not found.")
    await database.delete(row)
    await database.flush()
    return await mine(database, user)


def matches(alert):
    row = PublicListingRow
    conditions = [row.approved_at > alert.created_at]
    if alert.area_id is not None:
        conditions.append(
            or_(
                and_(row.location_kind == "neighborhood", row.location_node_id == alert.area_id),
                row.location_parent_id == alert.area_id,
            )
        )
    if alert.property_type is not None:
        conditions.append(row.property_type == alert.property_type)
    if alert.max_annual_rent_kobo is not None:
        conditions.append(row.annual_rent_kobo <= alert.max_annual_rent_kobo)
    return conditions


async def queue_matches(factory, limit=500) -> int:
    """Delete expired alerts, then queue one notice per newly listed matching house."""
    moment = now()
    count = 0
    async with factory() as database, database.begin():
        await database.execute(delete(HouseAlert).where(HouseAlert.expires_at <= moment))
        alerts = (
            await database.scalars(
                select(HouseAlert).order_by(HouseAlert.created_at, HouseAlert.id).limit(limit)
            )
        ).all()
        for alert in alerts:
            houses = (
                await database.scalars(
                    select(PublicListingRow.property_id)
                    .join(Property, Property.id == PublicListingRow.property_id)
                    .where(
                        *matches(alert),
                        PublicListingRow.approved_at > moment - FRESH,
                        PublicListingRow.valid_until > moment,
                        Property.owner_id != alert.user_id,
                    )
                    .order_by(PublicListingRow.approved_at, PublicListingRow.property_id)
                    .limit(MATCHES_PER_ALERT)
                )
            ).all()
            for property_id in houses:
                # The notice's own unique key makes each house reach a person once.
                if await notice.notify(
                    database,
                    alert.user_id,
                    "house_alert",
                    f"/listings/{property_id}",
                    f"house_alert:{property_id}",
                ):
                    count += 1
    return count
