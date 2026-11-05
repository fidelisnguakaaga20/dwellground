"""Tenant viewing requests and guarded address release (SRS 19-20). No email or SMS is sent."""

import uuid
from datetime import UTC, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.auth import User
from app.models.listing_details import ListingDetails
from app.models.property import Property
from app.models.viewing import Viewing, ViewingAddressReveal, ViewingEvent
from app.schemas.viewing import (
    ViewingAddress,
    ViewingDetail,
    ViewingEventView,
    ViewingList,
    ViewingSummary,
)
from app.services import notice, public_listing, publication
from app.services.enquiry import first_name, require_contactable

LAGOS = timezone(timedelta(hours=1))  # West Africa Time has no daylight saving
EARLIEST = (8, 0)
LATEST = (17, 0)
MIN_LEAD = timedelta(hours=24)
MAX_LEAD = timedelta(days=30)
OUTCOME_WINDOW = timedelta(days=14)
ADDRESS_AFTER = timedelta(days=1)
MAX_ACTIVE = 3
DAILY_REQUESTS = 5
MAX_VERSION = 200
DAY = timedelta(hours=24)
OPEN = ("requested", "proposed", "confirmed")
CLOSING = {
    "decline": "declined",
    "cancel": "cancelled",
    "attended": "completed",
    "not_attended": "no_show",
}
NOT_FOUND = "Viewing not found."
REQUEST = "viewings:request"


def utc_now():
    return datetime.now(UTC)


def valid_time(starts_at: datetime, moment: datetime) -> datetime:
    """A quarter-hour daylight slot in Lagos time, 24 hours to 30 days ahead."""
    if starts_at.tzinfo is None:
        raise HTTPException(422, "Include a time zone with the viewing time.")
    local = starts_at.astimezone(LAGOS)
    if local.minute % 15 or local.second or local.microsecond:
        raise HTTPException(422, "Choose a time on the quarter hour, such as 10:00 or 10:15.")
    if not EARLIEST <= (local.hour, local.minute) <= LATEST:
        raise HTTPException(422, "Choose a daylight time between 08:00 and 17:00 Lagos time.")
    if not moment + MIN_LEAD <= starts_at <= moment + MAX_LEAD:
        raise HTTPException(422, "Choose a time between 24 hours and 30 days from now.")
    return starts_at.astimezone(UTC)


def side(row: Viewing, user: User) -> str:
    return "tenant" if row.tenant_id == user.id else "owner"


def shown_state(row: Viewing, moment: datetime) -> str:
    if row.state in ("requested", "proposed") and row.starts_at <= moment:
        return "expired"
    return row.state


def allowed(row: Viewing, actor: str, moment: datetime) -> list[str]:
    """What this participant may do now. Publication is checked again when acting."""
    future = row.starts_at > moment
    if row.state in ("requested", "proposed") and future:
        result = ["confirm"] if row.proposed_by != actor else []
        result.append("propose")
        if actor == "owner":
            result.append("decline")
        return [*result, "cancel"]
    if row.state == "confirmed" and future:
        return ["propose", "cancel"]
    if row.state == "confirmed" and moment <= row.starts_at + OUTCOME_WINDOW:
        return ["attended", "not_attended"]
    return []


def needs_response(row: Viewing, actor: str, moment: datetime) -> bool:
    return "confirm" in allowed(row, actor, moment)


async def is_published(database, parent: Property) -> bool:
    state, _, _ = await publication.current_status(database, parent, publication.now())
    return state == "published"


async def summary(database, row: Viewing, user: User, moment) -> ViewingSummary:
    actor = side(row, user)
    parent = await database.get(Property, row.property_id)
    tenant = await database.get(User, row.tenant_id)
    return ViewingSummary(
        id=row.id,
        property_id=row.property_id,
        listing_label=(parent.label if actor == "owner" else None),
        counterpart="Owner" if actor == "tenant" else first_name(tenant),
        role=actor,
        state=shown_state(row, moment),
        starts_at=row.starts_at,
        proposed_by=row.proposed_by,
        version=row.version,
        actions=allowed(row, actor, moment),
        needs_response=needs_response(row, actor, moment),
        updated_at=row.updated_at,
    )


async def address_open(database, row: Viewing, parent: Property, moment) -> bool:
    """Confirmed, owner opted in, address recorded, inside the window and still published."""
    details = await database.get(ListingDetails, row.property_id)
    return (
        row.state == "confirmed"
        and details is not None
        and details.share_viewing_address is True
        and bool(parent.private_address)
        and moment <= row.starts_at + ADDRESS_AFTER
        and await is_published(database, parent)
    )


async def detail(database, row: Viewing, user: User) -> ViewingDetail:
    moment = utc_now()
    actor = side(row, user)
    parent = await database.get(Property, row.property_id)
    details = await database.get(ListingDetails, row.property_id)
    events = (
        await database.scalars(
            select(ViewingEvent)
            .where(ViewingEvent.viewing_id == row.id)
            .order_by(ViewingEvent.sequence)
        )
    ).all()
    views = (
        (
            await database.scalars(
                select(ViewingAddressReveal.created_at)
                .where(ViewingAddressReveal.viewing_id == row.id)
                .order_by(ViewingAddressReveal.created_at)
                .limit(50)
            )
        ).all()
        if actor == "owner"
        else []
    )
    return ViewingDetail(
        **(await summary(database, row, user, moment)).model_dump(),
        address_shared=bool(details and details.share_viewing_address is True),
        address_available=actor == "tenant" and await address_open(database, row, parent, moment),
        address_views=list(views),
        events=[
            ViewingEventView(
                sequence=event.sequence,
                actor=event.actor,
                action=event.action,
                starts_at=event.starts_at,
                created_at=event.created_at,
            )
            for event in events
        ],
    )


async def owned(database, user: User, viewing_id: uuid.UUID, lock=False) -> Viewing:
    row = await database.get(Viewing, viewing_id, with_for_update=lock)
    # Unknown and other people's viewings look the same.
    if row is None or user.id not in (row.tenant_id, row.owner_id):
        raise HTTPException(404, NOT_FOUND)
    return row


def record(database, row: Viewing, actor: str, action: str, moment) -> None:
    database.add(
        ViewingEvent(
            viewing_id=row.id,
            sequence=row.version,
            actor=actor,
            action=action,
            starts_at=row.starts_at,
            created_at=moment,
        )
    )


async def start(database, user: User, payload) -> ViewingDetail:
    require_contactable(user)
    # Locking the tenant row serializes concurrent requests against the caps.
    await database.get(User, user.id, with_for_update=True)
    retry = await database.scalar(
        select(Viewing).where(
            Viewing.tenant_id == user.id, Viewing.request_id == payload.request_id
        )
    )
    if retry is not None:
        if retry.property_id != payload.property_id:
            raise HTTPException(409, "This request id was already used for another viewing.")
        return await detail(database, retry, user)
    moment = utc_now()
    starts_at = valid_time(payload.starts_at, moment)
    parent, _ = await public_listing.published(database, payload.property_id, publication.now())
    if parent.owner_id == user.id:
        raise HTTPException(409, "You cannot request a viewing of your own listing.")
    active = (
        await database.scalars(
            select(Viewing.property_id).where(
                Viewing.tenant_id == user.id,
                Viewing.state.in_(OPEN),
                Viewing.starts_at > moment,
            )
        )
    ).all()
    if parent.id in active:
        raise HTTPException(409, "You already have a viewing for this rental. Change it there.")
    if len(active) >= MAX_ACTIVE:
        raise HTTPException(
            409, f"You can have up to {MAX_ACTIVE} upcoming viewings. Cancel one first."
        )
    recent = await database.scalar(
        select(func.count())
        .select_from(Viewing)
        .where(Viewing.tenant_id == user.id, Viewing.created_at > moment - DAY)
    )
    if recent >= DAILY_REQUESTS:
        raise HTTPException(
            429, f"You can request up to {DAILY_REQUESTS} viewings a day. Try again tomorrow."
        )
    row = Viewing(
        property_id=parent.id,
        tenant_id=user.id,
        owner_id=parent.owner_id,
        request_id=payload.request_id,
        state="requested",
        starts_at=starts_at,
        proposed_by="tenant",
        version=1,
        created_at=moment,
        updated_at=moment,
    )
    database.add(row)
    await database.flush()
    record(database, row, "tenant", "request", moment)
    await database.flush()
    await notice.notify(database, row.owner_id, "viewing_requested", f"/account/viewings/{row.id}")
    return await detail(database, row, user)


async def change(database, user: User, viewing_id, action: str, payload) -> ViewingDetail:
    row = await owned(database, user, viewing_id, lock=True)
    actor = side(row, user)
    moment = utc_now()
    if payload.expected_version != row.version:
        raise HTTPException(409, "The viewing changed. Reload before continuing.")
    if action not in allowed(row, actor, moment):
        raise HTTPException(409, "This is not available for this viewing now. Reload the page.")
    if row.version >= MAX_VERSION:
        raise HTTPException(409, "This viewing has changed too often. Cancel it and start again.")
    if action in ("propose", "confirm"):
        if actor == "tenant":
            require_contactable(user)
        # A listing that stopped being published can still be cancelled, never arranged.
        await public_listing.published(database, row.property_id, publication.now())
    if action == "propose":
        starts_at = valid_time(payload.starts_at, moment)
        if starts_at == row.starts_at:
            raise HTTPException(422, "Choose a different time from the current one.")
        row.state, row.proposed_by, row.starts_at = "proposed", actor, starts_at
    elif action == "confirm":
        row.state = "confirmed"
    else:
        row.state, row.closed_by = CLOSING[action], actor
    row.version += 1
    row.updated_at = moment
    record(database, row, actor, action, moment)
    await database.flush()
    if action in ("propose", "confirm", "decline", "cancel"):
        await notice.notify(
            database,
            row.owner_id if actor == "tenant" else row.tenant_id,
            "viewing_updated",
            f"/account/viewings/{row.id}",
        )
    return await detail(database, row, user)


async def mine(database, user: User) -> ViewingList:
    moment = utc_now()
    rows = (
        await database.scalars(
            select(Viewing)
            .where((Viewing.tenant_id == user.id) | (Viewing.owner_id == user.id))
            .order_by(Viewing.updated_at.desc(), Viewing.id)
            .limit(200)
        )
    ).all()
    items = [await summary(database, row, user, moment) for row in rows]
    return ViewingList(items=items, needs_response=sum(item.needs_response for item in items))


async def address(database, user: User, viewing_id) -> ViewingAddress:
    row = await owned(database, user, viewing_id)
    if side(row, user) != "tenant":
        raise HTTPException(409, "Only the tenant of a confirmed viewing receives the address.")
    parent = await database.get(Property, row.property_id)
    moment = utc_now()
    if not await address_open(database, row, parent, moment):
        raise HTTPException(
            409,
            "The address is shared only for a confirmed viewing when the owner has chosen to "
            "share it. Agree a meeting point in your enquiry instead.",
        )
    database.add(ViewingAddressReveal(viewing_id=row.id, tenant_id=user.id, created_at=moment))
    await database.flush()
    return ViewingAddress(address=parent.private_address)
