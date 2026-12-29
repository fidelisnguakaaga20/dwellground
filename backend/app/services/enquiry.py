"""Tenant enquiries and logged contact reveals (SRS 19). No email or SMS is sent."""

import unicodedata
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import exists, func, select

from app.core.permissions import permissions_for
from app.models.auth import User
from app.models.enquiry import ContactReveal, EnquiryMessage, ListingEnquiry
from app.models.listing_details import ListingDetails
from app.models.notice import Notice
from app.models.property import Property
from app.schemas.enquiry import (
    ContactDetail,
    EnquiryDetail,
    EnquiryList,
    EnquiryMessageView,
    EnquirySummary,
    RevealList,
    RevealView,
)
from app.services import notice, public_listing, publication
from app.services.area_observation import CONTACT

MIN_BODY = 2
MAX_BODY = 1000
MAX_MESSAGES = 50
DAILY_ENQUIRIES = 5
DAILY_REVEALS = 10
DAY = timedelta(hours=24)
NOT_FOUND = "Enquiry not found."
ASK = "enquiries:ask"
# Decision 229: remind an owner once a renter's latest message has waited a day, but
# not for messages older than a week, so a long-ignored thread is not chased for ever.
WAIT_AFTER = timedelta(hours=24)
WAIT_UNTIL = timedelta(days=7)


def utc_now():
    return datetime.now(UTC)


def first_name(user: User) -> str:
    return (user.full_name.split() or ["Tenant"])[0][:40]


def clean(value: str) -> str:
    if any(
        unicodedata.category(character) in {"Cc", "Cf"} and not character.isspace()
        for character in value
    ):
        raise HTTPException(422, "Remove control or hidden characters from the message.")
    text = " ".join(unicodedata.normalize("NFKC", value).split())
    if not MIN_BODY <= len(text) <= MAX_BODY:
        raise HTTPException(422, f"Write between {MIN_BODY} and {MAX_BODY} characters.")
    if CONTACT.search(text):
        raise HTTPException(
            422,
            "Remove phone numbers, email addresses, handles and links. "
            "Contact details are shared only through the owner's chosen options.",
        )
    return text


# Decision 243: "Usually replies within a day" on the house page. Worked out on every read
# from the owner's own questions of the last 90 days, shown only when good, never anything
# negative: at least 3 questions and at least 80% answered within a day. A question under a
# day old that is still waiting does not count against the owner.
REPLY_WINDOW = timedelta(days=1)
REPLY_LOOKBACK = timedelta(days=90)
REPLY_MINIMUM = 3
REPLY_SHARE = 0.8


async def replies_quickly(database, owner_id) -> bool:
    moment = utc_now()
    first_reply = (
        select(func.min(EnquiryMessage.created_at))
        .where(EnquiryMessage.enquiry_id == ListingEnquiry.id, EnquiryMessage.author == "owner")
        .correlate(ListingEnquiry)
        .scalar_subquery()
    )
    rows = (
        await database.execute(
            select(ListingEnquiry.created_at, first_reply).where(
                ListingEnquiry.owner_id == owner_id,
                ListingEnquiry.created_at >= moment - REPLY_LOOKBACK,
            )
        )
    ).all()
    counted = [
        (asked, replied)
        for asked, replied in rows
        if replied is not None or asked <= moment - REPLY_WINDOW
    ]
    quick = sum(
        1 for asked, replied in counted if replied is not None and replied - asked <= REPLY_WINDOW
    )
    return len(counted) >= REPLY_MINIMUM and quick >= REPLY_SHARE * len(counted)


def require_messaging(user: User) -> None:
    """SRS-A-005: a confirmed email is enough to ask an owner questions in DWELLGROUND."""
    if user.email_verified_at is None:
        raise HTTPException(403, "Confirm your email address first.")


def require_contactable(user: User) -> None:
    """SRS-A-005: seeing an owner's number or arranging a viewing also needs a phone."""
    from app.services import phone_rule

    require_messaging(user)
    # Decision 214: the phone part applies only once real texts can be sent.
    if not phone_rule.confirmed(user):
        raise HTTPException(403, "Confirm your phone number first. It takes a minute.")


def participant(context) -> User:
    """Enquiries are for ordinary accounts only; staff never read them through these routes."""
    if context is None or context.user is None:
        raise HTTPException(401, "Sign in to continue.")
    roles = set(context.roles)
    if (
        not roles
        or not roles <= {"tenant", "landlord"}
        or "account:own" not in permissions_for(context.roles)
    ):
        raise HTTPException(403, "You do not have permission to perform this action.")
    return context.user


async def contact_options(database, parent: Property) -> list[str]:
    """Channels the owner opted into; empty unless the owner's phone is confirmed."""
    owner = await database.get(User, parent.owner_id)
    details = await database.get(ListingDetails, parent.id)
    if owner is None or owner.verified_phone is None or details is None:
        return []
    return [
        channel
        for channel, chosen in (
            ("phone", details.share_phone),
            ("whatsapp", details.share_whatsapp),
        )
        if chosen is True
    ]


def message_view(message: EnquiryMessage) -> EnquiryMessageView:
    return EnquiryMessageView(
        sequence=message.sequence,
        author=message.author,
        body=message.body,
        created_at=message.created_at,
    )


async def summary(database, row: ListingEnquiry, user: User) -> EnquirySummary:
    role = "tenant" if row.tenant_id == user.id else "owner"
    parent = await database.get(Property, row.property_id)
    tenant = await database.get(User, row.tenant_id)
    read = row.tenant_read_count if role == "tenant" else row.owner_read_count
    return EnquirySummary(
        id=row.id,
        property_id=row.property_id,
        listing_label=(parent.label if role == "owner" else None),
        counterpart="Owner" if role == "tenant" else first_name(tenant),
        role=role,
        state=row.state,
        version=row.version,
        message_count=row.message_count,
        unread=row.message_count - read,
        updated_at=row.updated_at,
    )


async def detail(database, row: ListingEnquiry, user: User) -> EnquiryDetail:
    messages = (
        await database.scalars(
            select(EnquiryMessage)
            .where(EnquiryMessage.enquiry_id == row.id)
            .order_by(EnquiryMessage.sequence)
        )
    ).all()
    return EnquiryDetail(
        **(await summary(database, row, user)).model_dump(),
        messages=[message_view(message) for message in messages],
    )


async def owned(database, user: User, enquiry_id: uuid.UUID, lock=False) -> ListingEnquiry:
    row = await database.get(ListingEnquiry, enquiry_id, with_for_update=lock)
    # Unknown and other people's enquiries look the same.
    if row is None or user.id not in (row.tenant_id, row.owner_id):
        raise HTTPException(404, NOT_FOUND)
    return row


def add_message(database, row: ListingEnquiry, author: str, request_id, body, moment):
    row.message_count += 1
    database.add(
        EnquiryMessage(
            enquiry_id=row.id,
            sequence=row.message_count,
            author=author,
            request_id=request_id,
            body=body,
            created_at=moment,
        )
    )
    # The author has read everything up to their own message.
    if author == "tenant":
        row.tenant_read_count = row.message_count
    else:
        row.owner_read_count = row.message_count
    row.updated_at = moment


async def start(database, user: User, payload) -> EnquiryDetail:
    require_messaging(user)
    # Locking the tenant row serializes concurrent starts against the daily cap.
    await database.get(User, user.id, with_for_update=True)
    retry = await database.scalar(
        select(ListingEnquiry).where(
            ListingEnquiry.tenant_id == user.id, ListingEnquiry.request_id == payload.request_id
        )
    )
    if retry is not None:
        if retry.property_id != payload.property_id:
            raise HTTPException(409, "This request id was already used for another enquiry.")
        return await detail(database, retry, user)
    body = clean(payload.body)
    moment = utc_now()
    parent, _ = await public_listing.published(database, payload.property_id, publication.now())
    if parent.owner_id == user.id:
        raise HTTPException(409, "You cannot enquire about your own listing.")
    existing = await database.scalar(
        select(ListingEnquiry).where(
            ListingEnquiry.tenant_id == user.id,
            ListingEnquiry.property_id == parent.id,
            ListingEnquiry.state == "open",
        )
    )
    if existing is not None:
        raise HTTPException(409, "You already have an open enquiry for this rental. Reply there.")
    recent = await database.scalar(
        select(func.count())
        .select_from(ListingEnquiry)
        .where(ListingEnquiry.tenant_id == user.id, ListingEnquiry.created_at > moment - DAY)
    )
    if recent >= DAILY_ENQUIRIES:
        raise HTTPException(
            429, f"You can start up to {DAILY_ENQUIRIES} enquiries a day. Try again tomorrow."
        )
    # Every enquiry holds at least one message: the head is written already counting the
    # question, then the question itself, inside the same transaction.
    row = ListingEnquiry(
        property_id=parent.id,
        tenant_id=user.id,
        owner_id=parent.owner_id,
        request_id=payload.request_id,
        state="open",
        version=1,
        message_count=1,
        tenant_read_count=1,
        owner_read_count=0,
        created_at=moment,
        updated_at=moment,
    )
    database.add(row)
    await database.flush()
    database.add(
        EnquiryMessage(
            enquiry_id=row.id,
            sequence=1,
            author="tenant",
            request_id=payload.request_id,
            body=body,
            created_at=moment,
        )
    )
    await database.flush()
    await notice.notify(
        database, row.owner_id, "enquiry_message", f"/account/enquiries/{row.id}", collapse=True
    )
    return await detail(database, row, user)


async def reply(database, user: User, enquiry_id, payload) -> EnquiryDetail:
    row = await owned(database, user, enquiry_id, lock=True)
    author = "tenant" if row.tenant_id == user.id else "owner"
    retry = await database.scalar(
        select(EnquiryMessage).where(
            EnquiryMessage.enquiry_id == row.id, EnquiryMessage.request_id == payload.request_id
        )
    )
    if retry is not None:
        return await detail(database, row, user)
    body = clean(payload.body)
    if row.state != "open":
        raise HTTPException(409, "This enquiry is closed.")
    if payload.expected_message_count != row.message_count:
        raise HTTPException(409, "New messages arrived. Reload before replying.")
    if row.message_count >= MAX_MESSAGES:
        raise HTTPException(
            409, f"An enquiry holds up to {MAX_MESSAGES} messages. Start a new one."
        )
    if author == "tenant":
        require_messaging(user)
    add_message(database, row, author, payload.request_id, body, utc_now())
    row.version += 1
    await database.flush()
    await notice.notify(
        database,
        row.owner_id if author == "tenant" else row.tenant_id,
        "enquiry_message",
        f"/account/enquiries/{row.id}",
        collapse=True,
    )
    return await detail(database, row, user)


async def close(database, user: User, enquiry_id, expected_version) -> EnquiryDetail:
    row = await owned(database, user, enquiry_id, lock=True)
    if row.state == "closed":
        return await detail(database, row, user)
    if expected_version != row.version:
        raise HTTPException(409, "The enquiry changed. Reload before closing it.")
    row.state = "closed"
    row.closed_by = "tenant" if row.tenant_id == user.id else "owner"
    row.version += 1
    row.updated_at = utc_now()
    await database.flush()
    return await detail(database, row, user)


async def mark_read(database, user: User, enquiry_id, seen: int) -> EnquiryDetail:
    row = await owned(database, user, enquiry_id, lock=True)
    seen = min(max(seen, 0), row.message_count)
    if row.tenant_id == user.id:
        row.tenant_read_count = max(row.tenant_read_count, seen)
    else:
        row.owner_read_count = max(row.owner_read_count, seen)
    await database.flush()
    return await detail(database, row, user)


async def mine(database, user: User) -> EnquiryList:
    rows = (
        await database.scalars(
            select(ListingEnquiry)
            .where((ListingEnquiry.tenant_id == user.id) | (ListingEnquiry.owner_id == user.id))
            .order_by(ListingEnquiry.updated_at.desc(), ListingEnquiry.id)
            .limit(200)
        )
    ).all()
    items = [await summary(database, row, user) for row in rows]
    return EnquiryList(items=items, unread=sum(item.unread for item in items))


async def reveal(database, user: User, property_id, channel) -> ContactDetail:
    require_contactable(user)
    await database.get(User, user.id, with_for_update=True)
    parent, _ = await public_listing.published(database, property_id, publication.now())
    if parent.owner_id == user.id:
        raise HTTPException(409, "This is your own listing.")
    if channel not in await contact_options(database, parent):
        raise HTTPException(409, "The owner has not chosen to share this contact option.")
    moment = utc_now()
    already = await database.scalar(
        select(func.count())
        .select_from(ContactReveal)
        .where(
            ContactReveal.tenant_id == user.id,
            ContactReveal.property_id == parent.id,
            ContactReveal.created_at > moment - DAY,
        )
    )
    if not already:
        listings = await database.scalar(
            select(func.count(func.distinct(ContactReveal.property_id))).where(
                ContactReveal.tenant_id == user.id, ContactReveal.created_at > moment - DAY
            )
        )
        if listings >= DAILY_REVEALS:
            raise HTTPException(
                429,
                f"You can see contact details for up to {DAILY_REVEALS} rentals a day. "
                "Try again tomorrow or send an enquiry.",
            )
    owner = await database.get(User, parent.owner_id)
    database.add(
        ContactReveal(
            property_id=parent.id,
            tenant_id=user.id,
            owner_id=owner.id,
            channel=channel,
            created_at=moment,
        )
    )
    await database.flush()
    return ContactDetail(channel=channel, phone=owner.verified_phone)


async def reveals(database, user: User) -> RevealList:
    rows = (
        await database.execute(
            select(ContactReveal, Property.label, User.full_name)
            .join(Property, Property.id == ContactReveal.property_id)
            .join(User, User.id == ContactReveal.tenant_id)
            .where(ContactReveal.owner_id == user.id)
            .order_by(ContactReveal.created_at.desc(), ContactReveal.id)
            .limit(200)
        )
    ).all()
    return RevealList(
        items=[
            RevealView(
                property_id=row.property_id,
                listing_label=label,
                tenant=(name.split() or ["Tenant"])[0][:40],
                channel=row.channel,
                created_at=row.created_at,
            )
            for row, label, name in rows
        ]
    )


async def queue_waiting(factory, limit=500) -> int:
    """One reminder per unanswered renter message, sent to the owner a day later."""
    moment = utc_now()
    key = func.concat("enquiry_waiting:", ListingEnquiry.id, ":", ListingEnquiry.message_count)
    count = 0
    async with factory() as database, database.begin():
        rows = (
            await database.execute(
                select(ListingEnquiry.id, ListingEnquiry.owner_id, ListingEnquiry.message_count)
                .join(
                    EnquiryMessage,
                    (EnquiryMessage.enquiry_id == ListingEnquiry.id)
                    & (EnquiryMessage.sequence == ListingEnquiry.message_count),
                )
                .where(
                    ListingEnquiry.state == "open",
                    EnquiryMessage.author == "tenant",
                    EnquiryMessage.created_at <= moment - WAIT_AFTER,
                    EnquiryMessage.created_at > moment - WAIT_UNTIL,
                    ~exists().where(
                        Notice.user_id == ListingEnquiry.owner_id, Notice.dedupe_key == key
                    ),
                )
                .order_by(EnquiryMessage.created_at, ListingEnquiry.id)
                .limit(limit)
            )
        ).all()
        for enquiry_id, owner_id, number in rows:
            if await notice.notify(
                database,
                owner_id,
                "enquiry_waiting",
                f"/account/enquiries/{enquiry_id}",
                f"enquiry_waiting:{enquiry_id}:{number}",
            ):
                count += 1
    return count
