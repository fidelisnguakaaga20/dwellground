"""In-app notices with a transactional outbox of email/SMS deliveries (F28).

Notices hold a fixed sentence and an in-app link only. Contact details are read from the
account at send time and never stored in the queue. Delivery is at least once.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.models.auth import User
from app.models.notice import Notice, NoticeDelivery, NotificationPreference
from app.models.viewing import Viewing
from app.schemas.notice import (
    DeliveryList,
    DeliveryView,
    NoticeList,
    NoticeView,
    PreferenceView,
)

OPERATE = "notifications:operate"
TEXT = {
    "enquiry_message": "You have a new message about a rental.",
    "viewing_requested": "Someone asked to view your rental.",
    "viewing_updated": "A viewing you are part of has changed.",
    "viewing_reminder": "Reminder: you have a confirmed viewing within the next day.",
    "report_closed": "We have finished reviewing a report you made.",
    "listing_suspended": "One of your listings has been paused while we review it.",
    "house_alert": "A new house that matches your alert is listed on DWELLGROUND.",
    "enquiry_waiting": "A renter is still waiting for your reply about your house.",
    "saved_gone": "A house you saved has been rented or taken off DWELLGROUND.",
    "saved_new_rent": "The rent of a house you saved has changed.",
}
# Account-safety notices go by email even when the person switched email notices off.
REQUIRED = {"listing_suspended"}
MAX_ATTEMPTS = 5
BACKOFF = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1))
LEASE = timedelta(minutes=2)
MAX_MANUAL_RETRIES = 3
REMINDER_WINDOW = timedelta(hours=24)


def utc_now():
    return datetime.now(UTC)


def first_name(user: User) -> str:
    # Same rule as enquiries; kept local because enquiries import this module.
    return (user.full_name.split() or ["Account"])[0][:40]


async def preferences(database, user_id) -> tuple[bool, bool, int]:
    row = await database.get(NotificationPreference, user_id)
    return (row.email, row.sms, row.version) if row else (True, False, 0)


async def notify(database, user_id, kind, link, dedupe_key=None, collapse=False) -> bool:
    """Adds a notice and its deliveries inside the caller's transaction; False if skipped."""
    if collapse:
        # Repeat messages wait behind an unread notice for the same thread.
        waiting = await database.scalar(
            select(Notice.id)
            .where(
                Notice.user_id == user_id,
                Notice.kind == kind,
                Notice.link == link,
                Notice.read_at.is_(None),
            )
            .limit(1)
        )
        if waiting is not None:
            return False
    moment = utc_now()
    notice_id = await database.scalar(
        insert(Notice)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            kind=kind,
            link=link,
            dedupe_key=dedupe_key,
            created_at=moment,
        )
        .on_conflict_do_nothing(constraint="uq_notices_dedupe")
        .returning(Notice.id)
    )
    if notice_id is None:
        return False  # already queued under this dedupe key
    user = await database.get(User, user_id)
    email, sms, _ = await preferences(database, user_id)
    channels = []
    if user.email_verified_at and (email or kind in REQUIRED):
        channels.append("email")
    if user.verified_phone and sms:
        channels.append("sms")
    for channel in channels:
        database.add(
            NoticeDelivery(
                notice_id=notice_id,
                channel=channel,
                state="pending",
                attempts=0,
                manual_retries=0,
                next_attempt_at=moment,
                created_at=moment,
                updated_at=moment,
            )
        )
    await database.flush()
    return True


# ---------------------------------------------------------------- the account's own view


def notice_view(row: Notice) -> NoticeView:
    return NoticeView(
        id=row.id,
        kind=row.kind,
        text=TEXT[row.kind],
        link=row.link,
        created_at=row.created_at,
        read=row.read_at is not None,
    )


async def mine(database, user: User) -> NoticeList:
    rows = (
        await database.scalars(
            select(Notice)
            .where(Notice.user_id == user.id)
            .order_by(Notice.created_at.desc(), Notice.id.desc())
            .limit(100)
        )
    ).all()
    unread = await database.scalar(
        select(func.count())
        .select_from(Notice)
        .where(Notice.user_id == user.id, Notice.read_at.is_(None))
    )
    return NoticeList(items=[notice_view(row) for row in rows], unread=unread)


async def mark_read(database, user: User, payload) -> NoticeList:
    anchor = await database.get(Notice, payload.up_to)
    if anchor is None or anchor.user_id != user.id:
        raise HTTPException(404, "Notice not found.")
    await database.execute(
        update(Notice)
        .where(
            Notice.user_id == user.id,
            Notice.read_at.is_(None),
            Notice.created_at <= anchor.created_at,
        )
        .values(read_at=utc_now())
    )
    return await mine(database, user)


async def preference_view(database, user: User) -> PreferenceView:
    email, sms, version = await preferences(database, user.id)
    return PreferenceView(
        email=email,
        sms=sms,
        email_available=user.email_verified_at is not None,
        sms_available=user.verified_phone is not None,
        version=version,
    )


async def change_preferences(database, user: User, payload) -> PreferenceView:
    if payload.sms and user.verified_phone is None:
        raise HTTPException(422, "Confirm your phone number before turning on text messages.")
    row = await database.get(NotificationPreference, user.id, with_for_update=True)
    if payload.expected_version != (row.version if row else 0):
        raise HTTPException(409, "Your settings changed. Reload before saving.")
    moment = utc_now()
    if row is None:
        row = NotificationPreference(user_id=user.id, version=0)
        database.add(row)
    elif row.version >= 1000:
        raise HTTPException(409, "These settings have changed too often.")
    row.email, row.sms = payload.email, payload.sms
    row.version += 1
    row.updated_at = moment
    try:
        await database.flush()
    except IntegrityError as error:  # a concurrent first save
        raise HTTPException(409, "Your settings changed. Reload before saving.") from error
    return await preference_view(database, user)


# ---------------------------------------------------------------- the worker


async def claim(factory, token, limit):
    """Leases due deliveries; rows whose final attempt's lease ran out become failed."""
    moment = utc_now()
    async with factory() as database, database.begin():
        rows = (
            await database.scalars(
                select(NoticeDelivery)
                .where(
                    or_(
                        and_(
                            NoticeDelivery.state == "pending",
                            NoticeDelivery.next_attempt_at <= moment,
                        ),
                        and_(
                            NoticeDelivery.state == "sending",
                            NoticeDelivery.lease_expires_at <= moment,
                        ),
                    )
                )
                .order_by(NoticeDelivery.next_attempt_at, NoticeDelivery.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        ).all()
        claimed = []
        for row in rows:
            row.updated_at = moment
            if row.attempts >= MAX_ATTEMPTS:
                row.state, row.last_error = "failed", "sink_failed"
                row.lease_token = row.lease_expires_at = None
                continue
            row.state, row.lease_token = "sending", token
            row.lease_expires_at = moment + LEASE
            row.attempts += 1
            claimed.append((row.id, row.notice_id, row.channel))
    return claimed


async def attempt(factory, mailbox, sms_mailbox, notice_id, channel):
    """Writes one message to the sink; returns (state, error)."""
    async with factory() as database, database.begin():
        notice = await database.get(Notice, notice_id)
        user = await database.get(User, notice.user_id)
        email, sms, _ = await preferences(database, user.id)
        recipient = user.email if channel == "email" else user.verified_phone
        verified = user.email_verified_at if channel == "email" else user.phone_verified_at
        enabled = (email or notice.kind in REQUIRED) if channel == "email" else sms
        kind, link = notice.kind, notice.link
        active = user.status == "active"
    if not active:
        return "cancelled", "account_inactive"
    if not enabled:
        return "cancelled", "channel_disabled"
    if not recipient or verified is None:
        return "cancelled", "recipient_missing"
    sink = mailbox if channel == "email" else sms_mailbox
    try:
        await sink.deliver_notice(recipient, TEXT[kind], link)
    except ValueError:
        return "failed", "recipient_unsupported"
    except Exception:  # noqa: BLE001 - sink diagnostics may hold contact details; never forward
        return "retry", "sink_failed"
    return "sent", None


async def record(factory, delivery_id, token, state, error):
    moment = utc_now()
    async with factory() as database, database.begin():
        row = await database.get(NoticeDelivery, delivery_id, with_for_update=True)
        # A stale worker whose lease was taken over must not overwrite the newer result.
        if row is None or row.state != "sending" or row.lease_token != token:
            return False
        row.lease_token = row.lease_expires_at = None
        row.updated_at, row.last_error = moment, error
        if state == "retry":
            if row.attempts >= MAX_ATTEMPTS:
                row.state = "failed"
            else:
                row.state = "pending"
                row.next_attempt_at = moment + BACKOFF[row.attempts - 1]
        else:
            row.state = state
            if state == "sent":
                row.sent_at = moment
    return True


async def deliver_due(factory, mailbox, sms_mailbox, limit=20) -> int:
    token = uuid.uuid4()
    finished = 0
    for delivery_id, notice_id, channel in await claim(factory, token, limit):
        state, error = await attempt(factory, mailbox, sms_mailbox, notice_id, channel)
        finished += await record(factory, delivery_id, token, state, error)
    return finished


async def queue_reminders(factory, limit=500) -> int:
    """Once per confirmed time: a reminder when the viewing is under a day away."""
    moment = utc_now()
    count = 0
    async with factory() as database, database.begin():
        rows = (
            await database.scalars(
                select(Viewing)
                .where(
                    Viewing.state == "confirmed",
                    Viewing.starts_at > moment,
                    Viewing.starts_at <= moment + REMINDER_WINDOW,
                )
                .order_by(Viewing.starts_at, Viewing.id)
                .limit(limit)
            )
        ).all()
        for row in rows:
            key = f"viewing_reminder:{row.id}:{row.starts_at.astimezone(UTC).isoformat()}"
            for user_id in (row.tenant_id, row.owner_id):
                await notify(
                    database, user_id, "viewing_reminder", f"/account/viewings/{row.id}", key
                )
                count += 1
    return count


# ---------------------------------------------------------------- administrators


def can_retry(row: NoticeDelivery) -> bool:
    return row.state == "failed" and row.manual_retries < MAX_MANUAL_RETRIES


async def deliveries(database, failed_only: bool) -> DeliveryList:
    statement = select(NoticeDelivery, Notice.kind, Notice.user_id).join(
        Notice, Notice.id == NoticeDelivery.notice_id
    )
    if failed_only:
        statement = statement.where(NoticeDelivery.state == "failed")
    rows = (
        await database.execute(
            statement.order_by(NoticeDelivery.updated_at.desc(), NoticeDelivery.id).limit(200)
        )
    ).all()
    counts = dict(
        (
            await database.execute(
                select(NoticeDelivery.state, func.count())
                .where(NoticeDelivery.state.in_(("failed", "pending")))
                .group_by(NoticeDelivery.state)
            )
        ).all()
    )
    items = []
    for row, kind, user_id in rows:
        items.append(
            DeliveryView(
                id=row.id,
                kind=kind,
                channel=row.channel,
                state=row.state,
                attempts=row.attempts,
                manual_retries=row.manual_retries,
                last_error=row.last_error,
                account_name=first_name(await database.get(User, user_id)),
                created_at=row.created_at,
                updated_at=row.updated_at,
                next_attempt_at=row.next_attempt_at,
                can_retry=can_retry(row),
            )
        )
    return DeliveryList(
        items=items, failed=counts.get("failed", 0), pending=counts.get("pending", 0)
    )


async def retry(database, delivery_id, payload) -> DeliveryList:
    row = await database.get(NoticeDelivery, delivery_id, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Delivery not found.")
    if payload.expected_manual_retries != row.manual_retries:
        raise HTTPException(409, "This delivery changed. Reload the list.")
    if not can_retry(row):
        raise HTTPException(409, "Only a failed delivery can be retried, up to three times.")
    moment = utc_now()
    row.state, row.attempts, row.last_error = "pending", 0, None
    row.manual_retries += 1
    row.next_attempt_at = row.updated_at = moment
    await database.flush()
    return await deliveries(database, failed_only=True)
