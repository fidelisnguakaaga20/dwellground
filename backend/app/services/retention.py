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

Step 2 (decision 155): identity/authority documents and visit photographs lose their
files 90 days after the review decision (sooner if their bound evidence policy says so);
the rows, digests and review outcome stay. Linked drafts untouched for 12 months,
rejected applications after 12 months and listings 2 years after they end are retired:
archived through the normal archive path, their text, address, messages and files
removed, and a marker kept. Each file deletion is recorded and committed before the file
is removed, so recovery checks can tell a scheduled deletion from damage. Anything under
an open report, an in-progress review, a running job or a live access grant is held.
"""

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import (
    String,
    and_,
    case,
    cast,
    delete,
    exists,
    false,
    func,
    literal,
    or_,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError

import app.models  # noqa: F401  (registers every table for the link scan)
from app.models.auth import (
    AccountClosureRequest,
    AuthAuditLog,
    AuthChallenge,
    AuthSession,
    ExternalIdentity,
    GoogleAttempt,
    MfaBackupCode,
    PhoneChallenge,
    StaffInvite,
    StaffMfa,
    User,
)
from app.models.availability import AvailabilityEvent, RentalAvailability
from app.models.base import Base
from app.models.enquiry import EnquiryMessage, ListingEnquiry
from app.models.evidence import EvidenceDocument
from app.models.evidence_access import EvidenceAccessGrant
from app.models.evidence_policy import EvidencePolicyRevision
from app.models.evidence_render import (
    EvidenceDerivativePage,
    EvidenceRenderAttempt,
    EvidenceRenderJob,
)
from app.models.evidence_scan import EvidenceScanJob
from app.models.geography import PropertyLocation, PropertyLocationEvent
from app.models.house_alert import HouseAlert
from app.models.listing_details import ListingDetails, ListingDetailsEvent
from app.models.media import MediaJob
from app.models.notice import Notice, NoticeDelivery, NotificationPreference
from app.models.photo import PropertyPhoto
from app.models.property import Property, PropertyEvent
from app.models.publication import ListingPublication, ListingPublicationEvent
from app.models.rejection import ReviewRejection
from app.models.rental import RentalCharge, RentalEvent, RentalOffer
from app.models.report import UserReport, UserReportEvent, ViewingFeedback
from app.models.retention import MediaErasure, PropertyRetirement
from app.models.review import ListingReview
from app.models.saved_listing import SavedListing
from app.models.stay_demand import StayDemandAnswer
from app.models.street_facts import StreetFactCheck, StreetFacts
from app.models.viewing import Viewing
from app.models.visit_photo import VisitPhoto, VisitPhotoConsentEvent
from app.models.visit_photo_access import VisitPhotoAccessGrant
from app.models.visit_photo_render import (
    VisitPhotoDerivative,
    VisitPhotoRenderAttempt,
    VisitPhotoRenderJob,
)
from app.models.visit_photo_scan import VisitPhotoScanJob
from app.schemas.privacy import RetentionItem, RetentionSchedule
from app.services.lifecycle import record_change

CLOSURE_GRACE = timedelta(days=30)
AUTH_LOG_RETENTION = timedelta(days=365)
STAY_ANSWER_RETENTION = timedelta(days=365)
DRAFT_RETENTION = timedelta(days=365)
REPORT_RETENTION = timedelta(days=730)
EVIDENCE_RETENTION = timedelta(days=90)
REJECTED_RETENTION = timedelta(days=365)
LISTING_RETENTION = timedelta(days=730)
BATCH = 100
RETIRED_LABEL = "Removed under the retention schedule"
ENDED_MESSAGE = "Message removed after the listing ended."
OPEN_REPORTS = ("open", "reviewing")
LIVE_JOBS = ("pending", "running", "retry")
ANONYMOUS_NAME = "Closed account"
REMOVED_MESSAGE = "Message removed after the account closed."
# Not a valid Argon2 hash, so no password can ever match it.
UNUSABLE_PASSWORD = "!anonymised"

SCHEDULE = (
    (
        "drafts",
        "Unsubmitted listing drafts",
        "12 months after the last edit",
        "Deleted; drafts with photos keep only an empty archived record",
    ),
    (
        "rejected",
        "Rejected applications",
        "12 months",
        "Details, address and files removed; the decision is kept",
    ),
    (
        "listings",
        "Listing history",
        "2 years after the listing ends",
        "Details, address, messages and photos removed; the outcome is kept",
    ),
    (
        "evidence",
        "Identity documents and visit photos",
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
    (
        "stay_question",
        "Answers to the optional short-stay question",
        "12 months after the answer was last changed",
        "Deleted",
    ),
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
        HouseAlert,
        StayDemandAnswer,
        StreetFactCheck,
        ExternalIdentity,
        GoogleAttempt,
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


async def prune_stay_answers(factory, moment=None) -> int:
    moment = moment or utc_now()
    async with factory() as database, database.begin():
        result = await database.execute(
            delete(StayDemandAnswer).where(
                StayDemandAnswer.changed_at < moment - STAY_ANSWER_RETENTION
            )
        )
        return result.rowcount or 0


# A draft's own private rows, deleted with it (children before parents).
OWN_PROPERTY_TABLES = {
    "property_events",
    "listing_details",
    "property_locations",
    "rental_offers",
    "street_facts",
}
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


def untouched(moment, period):
    """The owner has edited neither the property nor its own records within `period`."""
    cutoff = moment - period
    recent = or_(
        exists().where(RentalOffer.property_id == Property.id, RentalOffer.updated_at > cutoff),
        exists().where(
            ListingDetails.property_id == Property.id, ListingDetails.updated_at > cutoff
        ),
        exists().where(
            PropertyLocation.property_id == Property.id, PropertyLocation.updated_at > cutoff
        ),
        exists().where(StreetFacts.property_id == Property.id, StreetFacts.updated_at > cutoff),
        exists().where(
            RentalOffer.property_id == Property.id,
            RentalAvailability.offer_id == RentalOffer.id,
            RentalAvailability.declared_at > cutoff,
        ),
    )
    return and_(Property.updated_at <= cutoff, ~recent)


def stale_drafts(moment):
    """Drafts (or archived drafts) whose owner has edited nothing for 12 months."""
    return and_(Property.state.in_(("draft", "archived")), untouched(moment, DRAFT_RETENTION))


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
        StreetFacts,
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


# ---- Step 2: scheduled file deletion and listing retirement (decision 155) ----


def hexed(column):
    return func.replace(cast(column, String), "-", "")


def original_path(column):
    return func.concat("evidence/", hexed(column), ".quarantine")


def decided_at():
    """The latest review decision on the correlated property (approval, suspension,
    rejection or archive), or NULL when none has been made."""
    return func.greatest(
        select(func.max(ListingPublicationEvent.created_at))
        .where(ListingPublicationEvent.property_id == Property.id)
        .scalar_subquery(),
        select(func.max(ReviewRejection.created_at))
        .where(ReviewRejection.property_id == Property.id)
        .scalar_subquery(),
        Property.archived_at,
    )


def open_report():
    return exists().where(UserReport.property_id == Property.id, UserReport.state.in_(OPEN_REPORTS))


def review_after(decided):
    """A newer review is in progress, so earlier evidence may still be needed."""
    return exists().where(
        ListingReview.property_id == Property.id,
        ListingReview.state == "submitted",
        ListingReview.submitted_at > func.coalesce(decided, func.to_timestamp(0)),
    )


async def policy_days(database):
    """Shorter raw-file periods set by recorded evidence policies, by version and digest."""
    from app.services import evidence_policy

    by_version, by_digest = {}, {}
    for revision in (await database.scalars(select(EvidencePolicyRevision))).all():
        try:
            rules = evidence_policy.values(revision).rules
        except ValueError:
            continue  # An unreadable revision never shortens or extends anything.
        for rule in rules:
            if rule.raw_retention_days and rule.raw_retention_days < EVIDENCE_RETENTION.days:
                by_version[(revision.version, rule.category)] = rule.raw_retention_days
                by_digest[(revision.digest, rule.category)] = rule.raw_retention_days
    return by_version, by_digest


def period_days(whens):
    default = EVIDENCE_RETENTION.days
    return case(*whens, else_=literal(default)) if whens else literal(default)


def ended_before(ended, days, moment):
    return ended <= literal(moment) - func.make_interval(0, 0, 0, days)


async def due_documents(database, moment, by_version, limit=BATCH, lock=False):
    decided = decided_at()
    ended = case(
        (EvidenceDocument.state != "quarantined", EvidenceDocument.withdrawn_at),
        (decided >= EvidenceDocument.created_at, decided),
        else_=None,
    )
    days = period_days(
        [
            (
                and_(
                    EvidenceDocument.policy_version == version,
                    EvidenceDocument.purpose == category,
                ),
                value,
            )
            for (version, category), value in by_version.items()
            if category in ("identity", "letting_authority")
        ]
    )
    pages = (
        select(EvidenceDerivativePage.id)
        .join(
            EvidenceRenderAttempt,
            EvidenceRenderAttempt.token == EvidenceDerivativePage.generation_token,
        )
        .where(EvidenceRenderAttempt.document_id == EvidenceDocument.id)
    )
    statement = (
        select(EvidenceDocument)
        .join(Property, Property.id == EvidenceDocument.property_id)
        .where(
            ended.is_not(None),
            ended_before(ended, days, moment),
            ~exists().where(MediaErasure.path == original_path(EvidenceDocument.id)),
            ~open_report(),
            ~review_after(decided),
            ~exists().where(
                EvidenceScanJob.document_id == EvidenceDocument.id,
                EvidenceScanJob.status.in_(LIVE_JOBS),
            ),
            ~exists().where(
                EvidenceRenderJob.document_id == EvidenceDocument.id,
                EvidenceRenderJob.status.in_(LIVE_JOBS),
            ),
            ~exists().where(
                EvidenceAccessGrant.page_id.in_(pages),
                EvidenceAccessGrant.revoked_at.is_(None),
                EvidenceAccessGrant.expires_at > moment,
            ),
        )
        .order_by(EvidenceDocument.id)
        .limit(limit)
    )
    if lock:
        statement = statement.with_for_update(skip_locked=True, of=EvidenceDocument)
    return (await database.scalars(statement)).all()


async def due_visit_photos(database, moment, by_digest, limit=BATCH, lock=False):
    decided = decided_at()
    ended = case(
        (VisitPhoto.state != "quarantined", VisitPhoto.withdrawn_at),
        (decided >= VisitPhoto.created_at, decided),
        else_=None,
    )
    days = period_days(
        [
            (VisitPhotoConsentEvent.policy_digest == digest, value)
            for (digest, category), value in by_digest.items()
            if category == "visit_evidence"
        ]
    )
    statement = (
        select(VisitPhoto)
        .join(Property, Property.id == VisitPhoto.property_id)
        .join(
            VisitPhotoConsentEvent,
            and_(
                VisitPhotoConsentEvent.property_id == VisitPhoto.property_id,
                VisitPhotoConsentEvent.version == VisitPhoto.consent_version,
            ),
        )
        .where(
            ended.is_not(None),
            ended_before(ended, days, moment),
            ~exists().where(MediaErasure.path == original_path(VisitPhoto.id)),
            ~open_report(),
            ~review_after(decided),
            ~exists().where(
                VisitPhotoScanJob.photo_id == VisitPhoto.id,
                VisitPhotoScanJob.status.in_(LIVE_JOBS),
            ),
            ~exists().where(
                VisitPhotoRenderJob.photo_id == VisitPhoto.id,
                VisitPhotoRenderJob.status.in_(LIVE_JOBS),
            ),
            ~exists().where(
                VisitPhotoAccessGrant.photo_id == VisitPhoto.id,
                VisitPhotoAccessGrant.revoked_at.is_(None),
                VisitPhotoAccessGrant.expires_at > moment,
            ),
        )
        .order_by(VisitPhoto.id)
        .limit(limit)
    )
    if lock:
        statement = statement.with_for_update(skip_locked=True, of=VisitPhoto)
    return (await database.scalars(statement)).all()


async def files_of_documents(database, ids):
    if not ids:
        return []
    rows = [
        (f"evidence/{row.id.hex}.quarantine", row.byte_size, row.content_digest)
        for row in (
            await database.scalars(select(EvidenceDocument).where(EvidenceDocument.id.in_(ids)))
        ).all()
    ]
    pages = await database.scalars(
        select(EvidenceDerivativePage)
        .join(
            EvidenceRenderAttempt,
            EvidenceRenderAttempt.token == EvidenceDerivativePage.generation_token,
        )
        .where(EvidenceRenderAttempt.document_id.in_(ids))
    )
    for page in pages.all():
        rows.append(
            (f"evidence_derivatives/{page.id.hex}.webp", page.byte_size, page.content_digest)
        )
    return rows


async def files_of_visit_photos(database, ids):
    if not ids:
        return []
    rows = [
        (f"evidence/{row.id.hex}.quarantine", row.byte_size, row.content_digest)
        for row in (await database.scalars(select(VisitPhoto).where(VisitPhoto.id.in_(ids)))).all()
    ]
    pages = await database.scalars(
        select(VisitPhotoDerivative)
        .join(
            VisitPhotoRenderAttempt,
            VisitPhotoRenderAttempt.token == VisitPhotoDerivative.generation_token,
        )
        .where(VisitPhotoRenderAttempt.photo_id.in_(ids))
    )
    for page in pages.all():
        rows.append(
            (f"evidence_derivatives/{page.id.hex}.webp", page.byte_size, page.content_digest)
        )
    return rows


async def files_of_listing_photos(database, property_id):
    photos = (
        await database.scalars(
            select(PropertyPhoto).where(PropertyPhoto.property_id == property_id)
        )
    ).all()
    rows = [(f"originals/{p.id.hex}.quarantine", p.byte_size, p.content_digest) for p in photos]
    if photos:
        jobs = await database.scalars(
            select(MediaJob).where(
                MediaJob.photo_id.in_([p.id for p in photos]),
                MediaJob.derivative_key.is_not(None),
            )
        )
        for job in jobs.all():
            rows.append(
                (
                    f"derivatives/{job.derivative_key.hex}.webp",
                    job.derivative_bytes,
                    job.derivative_digest,
                )
            )
    return rows


async def record_erasures(database, category, files, moment):
    """Records each not-yet-erased file; returns the paths to remove after commit."""
    paths = [path for path, _, _ in files]
    if not paths:
        return []
    done = set(
        (
            await database.scalars(select(MediaErasure.path).where(MediaErasure.path.in_(paths)))
        ).all()
    )
    fresh = []
    for path, size, digest in files:
        if path in done:
            continue
        database.add(
            MediaErasure(
                path=path,
                category=category,
                byte_size=size,
                content_digest=digest,
                erased_at=moment,
            )
        )
        done.add(path)
        fresh.append(path)
    await database.flush()
    return fresh


def remove_files(settings, paths) -> int:
    """Removes committed scheduled deletions; a failure leaves the file for the next run."""
    from app.services.media_recovery import media_directories

    if not paths:
        return 0
    directories = media_directories(settings)
    removed = 0
    for path in paths:
        kind, name = path.split("/", 1)
        target = directories[kind] / name
        try:
            if target.is_symlink() or not target.is_file():
                continue
            target.unlink()
            removed += 1
        except OSError:
            continue  # Open elsewhere (Windows) or already gone: swept next run.
    return removed


async def sweep_erased_files(factory, settings) -> int:
    """Removes files whose scheduled deletion committed but whose removal did not finish."""
    from app.services.media_recovery import media_directories

    present = []
    for kind, directory in media_directories(settings).items():
        if directory.is_dir() and not directory.is_symlink():
            present.extend(f"{kind}/{path.name}" for path in directory.iterdir())
    pending = []
    async with factory() as database:
        for start in range(0, len(present), 500):
            chunk = present[start : start + 500]
            pending.extend(
                (
                    await database.scalars(
                        select(MediaErasure.path).where(MediaErasure.path.in_(chunk))
                    )
                ).all()
            )
    return remove_files(settings, pending)


async def erase_evidence_files(factory, settings, moment=None) -> int:
    """Deletes the files of up to BATCH documents and BATCH visit photos that are due."""
    moment = moment or utc_now()
    async with factory() as database, database.begin():
        by_version, by_digest = await policy_days(database)
        documents = await due_documents(database, moment, by_version, lock=True)
        photos = await due_visit_photos(database, moment, by_digest, lock=True)
        files = await files_of_documents(database, [row.id for row in documents])
        paths = await record_erasures(database, "evidence", files, moment)
        files = await files_of_visit_photos(database, [row.id for row in photos])
        paths += await record_erasures(database, "visit_photos", files, moment)
    # Only after the deletion records committed; an uncertain commit keeps the files.
    remove_files(settings, paths)
    return len(documents) + len(photos)


def retirement_case(moment):
    """Which retirement rule applies to the correlated property, if any."""
    published_ever = exists().where(ListingPublication.property_id == Property.id)
    rejected_ever = exists().where(ReviewRejection.property_id == Property.id)
    in_review = exists().where(
        ListingReview.property_id == Property.id, ListingReview.state == "submitted"
    )
    last_rejection = (
        select(func.max(ReviewRejection.created_at))
        .where(ReviewRejection.property_id == Property.id)
        .scalar_subquery()
    )
    cutoff = moment - LISTING_RETENTION
    offers = select(RentalOffer.id).where(RentalOffer.property_id == Property.id)
    ended_listing = and_(
        published_ever,
        or_(
            and_(Property.state == "archived", Property.archived_at <= cutoff),
            and_(
                Property.state == "draft",
                untouched(moment, LISTING_RETENTION),
                # Not published for two years: availability lapsed and no new decision.
                ~exists().where(
                    RentalAvailability.offer_id.in_(offers),
                    RentalAvailability.expires_at > cutoff,
                ),
                ~exists().where(
                    ListingPublicationEvent.property_id == Property.id,
                    ListingPublicationEvent.created_at > cutoff,
                ),
            ),
        ),
    )
    rejected = and_(
        rejected_ever,
        ~published_ever,
        ~in_review,
        untouched(moment, REJECTED_RETENTION),
        last_rejection <= moment - REJECTED_RETENTION,
    )
    # Step 1 deletes bare stale drafts; linked ones (photos, withdrawn reviews...) retire.
    held_draft = and_(
        ~published_ever, ~rejected_ever, ~in_review, stale_drafts(moment), held_by_links()
    )
    return case(
        (ended_listing, literal("listings")),
        (rejected, literal("rejected")),
        (held_draft, literal("drafts")),
        else_=None,
    )


def file_activity(moment):
    """A running job or live access grant on any of the correlated property's files."""
    photos = select(PropertyPhoto.id).where(PropertyPhoto.property_id == Property.id)
    documents = select(EvidenceDocument.id).where(EvidenceDocument.property_id == Property.id)
    visits = select(VisitPhoto.id).where(VisitPhoto.property_id == Property.id)
    return or_(
        exists().where(MediaJob.photo_id.in_(photos), MediaJob.status == "running"),
        exists().where(
            EvidenceScanJob.document_id.in_(documents), EvidenceScanJob.status == "running"
        ),
        exists().where(
            EvidenceRenderJob.document_id.in_(documents), EvidenceRenderJob.status == "running"
        ),
        exists().where(
            VisitPhotoScanJob.photo_id.in_(visits), VisitPhotoScanJob.status == "running"
        ),
        exists().where(
            VisitPhotoRenderJob.photo_id.in_(visits), VisitPhotoRenderJob.status == "running"
        ),
        exists().where(
            EvidenceAccessGrant.property_id == Property.id,
            EvidenceAccessGrant.revoked_at.is_(None),
            EvidenceAccessGrant.expires_at > moment,
        ),
        exists().where(
            VisitPhotoAccessGrant.property_id == Property.id,
            VisitPhotoAccessGrant.revoked_at.is_(None),
            VisitPhotoAccessGrant.expires_at > moment,
        ),
    )


def retirable(moment):
    rule = retirement_case(moment)
    return rule, and_(
        rule.is_not(None),
        ~exists().where(PropertyRetirement.property_id == Property.id),
        ~open_report(),
        ~file_activity(moment),
    )


async def retire(database, record, rule, moment) -> list[str]:
    """Archives (if needed) and removes a listing's details, messages and files."""
    from app.services.property import archive

    if record.state == "draft":
        # The owner's own archive path: offer, availability, photos, evidence, review
        # and duties close exactly as when the owner archives it.
        await archive(database, record, await database.get(User, record.owner_id))
    record.label = RETIRED_LABEL
    record.area_description = None
    record.description = None
    record.private_address = None
    offers = select(RentalOffer.id).where(RentalOffer.property_id == record.id)
    await database.execute(
        update(RentalCharge)
        .where(RentalCharge.offer_id.in_(offers))
        .values(refund_conditions=None, receiving_party=None, payment_conditions=None)
    )
    enquiries = select(ListingEnquiry.id).where(ListingEnquiry.property_id == record.id)
    await database.execute(
        update(EnquiryMessage)
        .where(EnquiryMessage.enquiry_id.in_(enquiries), EnquiryMessage.body != ENDED_MESSAGE)
        .values(body=ENDED_MESSAGE)
    )
    viewings = select(Viewing.id).where(Viewing.property_id == record.id)
    await database.execute(
        update(ViewingFeedback)
        .where(ViewingFeedback.viewing_id.in_(viewings), ViewingFeedback.comment != "")
        .values(comment="")
    )
    await database.execute(delete(SavedListing).where(SavedListing.property_id == record.id))
    documents = (
        await database.scalars(
            select(EvidenceDocument.id).where(EvidenceDocument.property_id == record.id)
        )
    ).all()
    visits = (
        await database.scalars(select(VisitPhoto.id).where(VisitPhoto.property_id == record.id))
    ).all()
    files = await files_of_listing_photos(database, record.id)
    paths = await record_erasures(database, "listing_photos", files, moment)
    files = await files_of_documents(database, documents)
    paths += await record_erasures(database, "evidence", files, moment)
    files = await files_of_visit_photos(database, visits)
    paths += await record_erasures(database, "visit_photos", files, moment)
    database.add(PropertyRetirement(property_id=record.id, rule=rule, retired_at=moment))
    await database.flush()
    return paths


async def retire_due(factory, settings, moment=None) -> int:
    """Retires up to BATCH listings due under the drafts, rejected or listings rules."""
    moment = moment or utc_now()
    retired, paths = 0, []
    async with factory() as database, database.begin():
        rule, condition = retirable(moment)
        rows = (
            await database.execute(
                select(Property, rule.label("rule"))
                .where(condition)
                .order_by(Property.updated_at, Property.id)
                .limit(BATCH)
                .with_for_update(skip_locked=True, of=Property)
            )
        ).all()
        for record, name in rows:
            try:
                async with database.begin_nested():
                    removable = await retire(database, record, name, moment)
            except IntegrityError, HTTPException:
                continue  # Something changed underneath: keep it and retry next run.
            paths += removable
            retired += 1
    # Only after the deletion records committed; an uncertain commit keeps the files.
    remove_files(settings, paths)
    return retired


async def due(database, moment=None) -> dict[str, int]:
    """Counts what the schedule makes due now, changing nothing."""
    moment = moment or utc_now()

    async def count(model, *conditions):
        return await database.scalar(select(func.count()).select_from(model).where(*conditions))

    by_version, by_digest = await policy_days(database)
    rule, condition = retirable(moment)
    retirements = dict(
        (
            await database.execute(
                select(rule.label("rule"), func.count())
                .select_from(Property)
                .where(condition)
                .group_by(rule)
            )
        ).all()
    )
    return {
        "closed_accounts": await count(
            AccountClosureRequest,
            AccountClosureRequest.anonymised_at.is_(None),
            AccountClosureRequest.created_at <= moment - CLOSURE_GRACE,
        ),
        "drafts": await count(Property, stale_drafts(moment), ~held_by_links()),
        "drafts_retired": retirements.get("drafts", 0),
        "rejected": retirements.get("rejected", 0),
        "listings": retirements.get("listings", 0),
        "evidence": len(await due_documents(database, moment, by_version, limit=None)),
        "visit_photos": len(await due_visit_photos(database, moment, by_digest, limit=None)),
        "reports": await count(UserReport, closed_reports(moment)),
        "sign_in_logs": await count(
            AuthAuditLog, AuthAuditLog.created_at < moment - AUTH_LOG_RETENTION
        ),
        "stay_answers": await count(
            StayDemandAnswer, StayDemandAnswer.changed_at < moment - STAY_ANSWER_RETENTION
        ),
    }


async def run_once(factory, moment=None, settings=None) -> dict[str, int]:
    if settings is None:
        from app.core.config import Settings

        settings = Settings()
    await sweep_erased_files(factory, settings)
    return {
        "anonymised": await anonymise_due(factory, moment),
        "drafts": await delete_stale_drafts(factory, moment),
        "retired": await retire_due(factory, settings, moment),
        "evidence": await erase_evidence_files(factory, settings, moment),
        "reports": await redact_old_reports(factory, moment),
        "sign_in_logs": await prune_auth_logs(factory, moment),
        "stay_answers": await prune_stay_answers(factory, moment),
    }
