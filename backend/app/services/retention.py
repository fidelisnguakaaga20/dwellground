"""Retention schedule, closure grace and anonymisation (F29 first delivery).

Every period here is PROPOSED, not legally approved (decision 150). A Nigerian
data-protection review must confirm them before real personal data is collected.
Accounts are anonymised rather than deleted because most rows are linked to other
people's enquiries, viewings, reports and review history.

Second delivery, step 1 (decision 152): bare drafts untouched for 12 months are
deleted, and the private notes of reports closed for 2 years are removed (reason and
outcome kept). A draft linked to anything beyond its owner's own private edits
(photos, evidence, reviews, publication, enquiries, reports...) is held, never
deleted. The link list is read from the schema, so tables added later are held too.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, exists, false, func, or_, select, update
from sqlalchemy.exc import IntegrityError

import app.models  # noqa: F401  (registers every table for the link scan)
from app.models.auth import (
    AccountClosureRequest,
    AuthAuditLog,
    AuthChallenge,
    AuthSession,
    MfaBackupCode,
    PhoneChallenge,
    StaffInvite,
    StaffMfa,
    User,
)
from app.models.availability import AvailabilityEvent, RentalAvailability
from app.models.base import Base
from app.models.enquiry import EnquiryMessage, ListingEnquiry
from app.models.geography import PropertyLocation, PropertyLocationEvent
from app.models.listing_details import ListingDetails, ListingDetailsEvent
from app.models.notice import Notice, NoticeDelivery, NotificationPreference
from app.models.property import Property, PropertyEvent
from app.models.rental import RentalCharge, RentalEvent, RentalOffer
from app.models.report import UserReport, UserReportEvent, ViewingFeedback
from app.models.saved_listing import SavedListing
from app.schemas.privacy import RetentionItem, RetentionSchedule
from app.services.lifecycle import record_change

CLOSURE_GRACE = timedelta(days=30)
AUTH_LOG_RETENTION = timedelta(days=365)
DRAFT_RETENTION = timedelta(days=365)
REPORT_RETENTION = timedelta(days=730)
BATCH = 100
ANONYMOUS_NAME = "Closed account"
REMOVED_MESSAGE = "Message removed after the account closed."
# Not a valid Argon2 hash, so no password can ever match it.
UNUSABLE_PASSWORD = "!anonymised"

SCHEDULE = (
    ("drafts", "Unsubmitted listing drafts", "12 months after the last edit", "Deleted"),
    ("rejected", "Rejected applications", "12 months", "Deleted; a minimal outcome is kept"),
    ("listings", "Listing history", "2 years after the listing ends", "Deleted or anonymised"),
    (
        "evidence",
        "Raw photos and documents",
        "90 days after the review decision",
        "Files deleted; the review outcome is kept",
    ),
    (
        "reports",
        "Reports and complaints",
        "2 years after resolution",
        "Private notes deleted; the reason and outcome are kept",
    ),
    ("payments", "Service payment records", "6 years", "Kept for tax records, then deleted"),
    ("security", "Sign-in and security logs", "12 months", "Deleted"),
    ("backups", "Backups", "35 days, rolling", "Overwritten"),
    (
        "closed",
        "Closed accounts",
        "30 days after closure",
        "Name, email, phone, password and messages removed; linked records anonymised",
    ),
)


def utc_now():
    return datetime.now(UTC)


def schedule() -> RetentionSchedule:
    return RetentionSchedule(
        status="proposed",
        items=[
            RetentionItem(category=key, label=label, period=period, outcome=outcome)
            for key, label, period, outcome in SCHEDULE
        ],
    )


def placeholder_email(user: User) -> str:
    # ".invalid" is reserved (RFC 2606), so this can never reach a real mailbox.
    return f"closed-{user.id.hex}@closed.invalid"


async def anonymise(database, user: User, closure: AccountClosureRequest, moment) -> None:
    owned_enquiries = select(ListingEnquiry.id).where(
        or_(ListingEnquiry.tenant_id == user.id, ListingEnquiry.owner_id == user.id)
    )
    tenant_side = select(ListingEnquiry.id).where(ListingEnquiry.tenant_id == user.id)
    owner_side = select(ListingEnquiry.id).where(ListingEnquiry.owner_id == user.id)
    await database.execute(
        update(EnquiryMessage)
        .where(
            EnquiryMessage.enquiry_id.in_(owned_enquiries),
            or_(
                and_(EnquiryMessage.author == "tenant", EnquiryMessage.enquiry_id.in_(tenant_side)),
                and_(EnquiryMessage.author == "owner", EnquiryMessage.enquiry_id.in_(owner_side)),
            ),
        )
        .values(body=REMOVED_MESSAGE)
    )
    await database.execute(
        update(ViewingFeedback).where(ViewingFeedback.author_id == user.id).values(comment="")
    )
    await database.execute(
        update(Property).where(Property.owner_id == user.id).values(private_address=None)
    )
    notices = select(Notice.id).where(Notice.user_id == user.id)
    await database.execute(delete(NoticeDelivery).where(NoticeDelivery.notice_id.in_(notices)))
    for model in (
        Notice,
        NotificationPreference,
        SavedListing,
        AuthSession,
        AuthChallenge,
        PhoneChallenge,
        MfaBackupCode,
        StaffMfa,
        StaffInvite,
    ):
        await database.execute(delete(model).where(model.user_id == user.id))
    user.full_name = ANONYMOUS_NAME
    user.email = placeholder_email(user)
    user.password_hash = UNUSABLE_PASSWORD
    user.verified_phone = None
    user.phone_verified_at = None
    user.email_verified_at = None
    closure.anonymised_at = moment
    record_change(database, user, user, "anonymised", "retention_schedule")


async def anonymise_due(factory, moment=None) -> int:
    """Anonymises up to BATCH accounts whose grace period has ended."""
    moment = moment or utc_now()
    async with factory() as database, database.begin():
        rows = (
            await database.execute(
                select(User, AccountClosureRequest)
                .join(AccountClosureRequest, AccountClosureRequest.user_id == User.id)
                .where(
                    User.status == "closed",
                    AccountClosureRequest.anonymised_at.is_(None),
                    AccountClosureRequest.created_at <= moment - CLOSURE_GRACE,
                )
                .order_by(AccountClosureRequest.created_at, User.id)
                .limit(BATCH)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for user, closure in rows:
            await anonymise(database, user, closure, moment)
        return len(rows)


async def prune_auth_logs(factory, moment=None) -> int:
    moment = moment or utc_now()
    async with factory() as database, database.begin():
        result = await database.execute(
            delete(AuthAuditLog).where(AuthAuditLog.created_at < moment - AUTH_LOG_RETENTION)
        )
        return result.rowcount or 0


# A draft's own private rows, deleted with it (children before parents).
OWN_PROPERTY_TABLES = {"property_events", "listing_details", "property_locations", "rental_offers"}
OWN_OFFER_TABLES = {"rental_charges", "rental_availability", "rental_events"}


def links(table_name, own, column):
    """EXISTS clauses for every other table that references `table_name`.id."""
    clauses = []
    for table in Base.metadata.sorted_tables:
        if table.name in own or table.name == table_name:
            continue
        for key in table.foreign_keys:
            if key.column.table.name == table_name and key.column.name == "id":
                clauses.append(exists().where(key.parent == column))
    return clauses


def held_by_links():
    """True when a draft is linked to anything beyond its owner's private edits."""
    offer_links = [
        exists().where(RentalOffer.property_id == Property.id, clause)
        for clause in links("rental_offers", OWN_OFFER_TABLES, RentalOffer.id)
    ]
    return or_(false(), *links("properties", OWN_PROPERTY_TABLES, Property.id), *offer_links)


def stale_drafts(moment):
    """Drafts (or archived drafts) whose owner has edited nothing for 12 months."""
    cutoff = moment - DRAFT_RETENTION
    recent = or_(
        exists().where(RentalOffer.property_id == Property.id, RentalOffer.updated_at > cutoff),
        exists().where(
            ListingDetails.property_id == Property.id, ListingDetails.updated_at > cutoff
        ),
        exists().where(
            PropertyLocation.property_id == Property.id, PropertyLocation.updated_at > cutoff
        ),
        exists().where(
            RentalOffer.property_id == Property.id,
            RentalAvailability.offer_id == RentalOffer.id,
            RentalAvailability.declared_at > cutoff,
        ),
    )
    return and_(Property.state.in_(("draft", "archived")), Property.updated_at <= cutoff, ~recent)


async def delete_draft(database, property_id) -> None:
    offers = select(RentalOffer.id).where(RentalOffer.property_id == property_id)
    for model in (AvailabilityEvent, RentalAvailability, RentalCharge, RentalEvent):
        await database.execute(delete(model).where(model.offer_id.in_(offers)))
    for model in (
        RentalOffer,
        ListingDetailsEvent,
        ListingDetails,
        PropertyLocationEvent,
        PropertyLocation,
        PropertyEvent,
    ):
        await database.execute(delete(model).where(model.property_id == property_id))
    await database.execute(delete(Property).where(Property.id == property_id))


async def delete_stale_drafts(factory, moment=None) -> int:
    """Deletes up to BATCH bare stale drafts; linked ones are held, never deleted."""
    moment = moment or utc_now()
    deleted = 0
    async with factory() as database, database.begin():
        ids = (
            await database.scalars(
                select(Property.id)
                .where(stale_drafts(moment), ~held_by_links())
                .order_by(Property.updated_at, Property.id)
                .limit(BATCH)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for property_id in ids:
            try:
                async with database.begin_nested():
                    await delete_draft(database, property_id)
                deleted += 1
            except IntegrityError:
                # A link appeared after the check (the database refuses): keep the draft.
                continue
    return deleted


def closed_reports(moment):
    has_notes = exists().where(
        UserReportEvent.report_id == UserReport.id, UserReportEvent.staff_note.is_not(None)
    )
    return and_(
        UserReport.state.in_(("resolved", "withdrawn")),
        UserReport.updated_at <= moment - REPORT_RETENTION,
        or_(UserReport.note != "", has_notes),
    )


async def redact_old_reports(factory, moment=None) -> int:
    """Removes private notes from reports closed for 2 years; reason and outcome stay."""
    moment = moment or utc_now()
    async with factory() as database, database.begin():
        ids = (
            await database.scalars(
                select(UserReport.id)
                .where(closed_reports(moment))
                .order_by(UserReport.updated_at, UserReport.id)
                .limit(BATCH)
                .with_for_update(skip_locked=True)
            )
        ).all()
        if ids:
            await database.execute(update(UserReport).where(UserReport.id.in_(ids)).values(note=""))
            await database.execute(
                update(UserReportEvent)
                .where(UserReportEvent.report_id.in_(ids))
                .values(staff_note=None)
            )
        return len(ids)


async def due(database, moment=None) -> dict[str, int]:
    """Counts what the schedule makes due now, changing nothing."""
    moment = moment or utc_now()

    async def count(model, *conditions):
        return await database.scalar(select(func.count()).select_from(model).where(*conditions))

    return {
        "closed_accounts": await count(
            AccountClosureRequest,
            AccountClosureRequest.anonymised_at.is_(None),
            AccountClosureRequest.created_at <= moment - CLOSURE_GRACE,
        ),
        "drafts": await count(Property, stale_drafts(moment), ~held_by_links()),
        "drafts_held": await count(Property, stale_drafts(moment), held_by_links()),
        "reports": await count(UserReport, closed_reports(moment)),
        "sign_in_logs": await count(
            AuthAuditLog, AuthAuditLog.created_at < moment - AUTH_LOG_RETENTION
        ),
    }


async def run_once(factory, moment=None) -> dict[str, int]:
    return {
        "anonymised": await anonymise_due(factory, moment),
        "drafts": await delete_stale_drafts(factory, moment),
        "reports": await redact_old_reports(factory, moment),
        "sign_in_logs": await prune_auth_logs(factory, moment),
    }
