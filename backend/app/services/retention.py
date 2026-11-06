"""Retention schedule, closure grace and anonymisation (F29 first delivery).

Every period here is PROPOSED, not legally approved (decision 150). A Nigerian
data-protection review must confirm them before real personal data is collected.
Accounts are anonymised rather than deleted because most rows are linked to other
people's enquiries, viewings, reports and review history.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, or_, select, update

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
from app.models.enquiry import EnquiryMessage, ListingEnquiry
from app.models.notice import Notice, NoticeDelivery, NotificationPreference
from app.models.property import Property
from app.models.report import ViewingFeedback
from app.models.saved_listing import SavedListing
from app.schemas.privacy import RetentionItem, RetentionSchedule
from app.services.lifecycle import record_change

CLOSURE_GRACE = timedelta(days=30)
AUTH_LOG_RETENTION = timedelta(days=365)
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
    ("reports", "Reports and complaints", "2 years after resolution", "Deleted"),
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


async def run_once(factory, moment=None) -> tuple[int, int]:
    return await anonymise_due(factory, moment), await prune_auth_logs(factory, moment)
