"""Private reports, moderation cases, rental outcomes and viewing feedback (SRS 21).

The reported person never sees a report. Nothing here is public, and no email or SMS is sent.
"""

import unicodedata
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.models.auth import User
from app.models.enquiry import ListingEnquiry
from app.models.property import Property
from app.models.report import (
    RentalOutcome,
    RentalOutcomeEvent,
    UserReport,
    UserReportEvent,
    ViewingFeedback,
)
from app.models.viewing import Viewing
from app.schemas.report import (
    CaseEvent,
    CaseList,
    CaseView,
    FeedbackStatus,
    FeedbackView,
    OutcomeView,
    ReportList,
    ReportView,
    StaffFeedback,
    StaffFeedbackList,
    StaffOutcome,
    StaffOutcomeList,
)
from app.services import notice, publication
from app.services.area_observation import CONTACT
from app.services.enquiry import first_name

MODERATE = "reports:moderate"
DAILY_REPORTS = 5
MAX_VERSION = 100
NOTE_LIMIT = 1000
STAFF_NOTE_LIMIT = 500
COMMENT_LIMIT = 500
FEEDBACK_WINDOW = timedelta(days=30)
DAY = timedelta(hours=24)
ACTIVE = ("open", "reviewing")
NOT_FOUND = "This is not available to report."
CASE_NOT_FOUND = "Report not found."


def utc_now():
    return datetime.now(UTC)


def clean(value: str, limit: int, contact_free: bool = True) -> str:
    """Normalizes optional free text; empty is allowed."""
    if any(
        unicodedata.category(character) in {"Cc", "Cf"} and not character.isspace()
        for character in value
    ):
        raise HTTPException(422, "Remove control or hidden characters from the text.")
    text = " ".join(unicodedata.normalize("NFKC", value).split())
    if len(text) > limit:
        raise HTTPException(422, f"Write at most {limit} characters.")
    if contact_free and CONTACT.search(text):
        raise HTTPException(
            422,
            "Remove phone numbers, account numbers, email addresses, handles and links. "
            "Describe what happened in words; our team can follow up.",
        )
    return text


def require_verified(user: User) -> None:
    if user.email_verified_at is None:
        raise HTTPException(403, "Confirm your email address first.")


# ---------------------------------------------------------------- reports


async def related(database, user: User, property_id) -> bool:
    """Whether this account has its own enquiry or viewing about the listing."""
    for model in (ListingEnquiry, Viewing):
        found = await database.scalar(
            select(model.id)
            .where(
                model.property_id == property_id,
                or_(model.tenant_id == user.id, model.owner_id == user.id),
            )
            .limit(1)
        )
        if found is not None:
            return True
    return False


async def subject_of(database, user: User, subject: str, subject_id):
    """The listing and the reported account; worked out here, never named by the reporter."""
    if subject == "listing":
        parent = await database.get(Property, subject_id)
        if parent is None:
            raise HTTPException(404, NOT_FOUND)
        if parent.owner_id == user.id:
            raise HTTPException(409, "You cannot report your own listing.")
        if not await related(database, user, parent.id):
            state, _, _ = await publication.current_status(database, parent)
            if state != "published":
                raise HTTPException(404, NOT_FOUND)
        return parent.id, parent.owner_id
    model = ListingEnquiry if subject == "enquiry" else Viewing
    row = await database.get(model, subject_id)
    # Unknown and other people's enquiries or viewings look the same.
    if row is None or user.id not in (row.tenant_id, row.owner_id):
        raise HTTPException(404, NOT_FOUND)
    return row.property_id, (row.owner_id if user.id == row.tenant_id else row.tenant_id)


def report_view(row: UserReport) -> ReportView:
    return ReportView(
        id=row.id,
        subject=row.subject,
        property_id=row.property_id,
        reason=row.reason,
        note=row.note,
        state=row.state,
        resolution=row.resolution,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def report_event(database, row: UserReport, actor_id, action, moment, detail=None, note=None):
    database.add(
        UserReportEvent(
            report_id=row.id,
            sequence=row.version,
            actor_id=actor_id,
            action=action,
            detail=detail,
            staff_note=note,
            created_at=moment,
        )
    )


async def file(database, user: User, payload) -> ReportView:
    require_verified(user)
    # Locking the reporter row serializes concurrent reports against the daily cap.
    await database.get(User, user.id, with_for_update=True)
    retry = await database.scalar(
        select(UserReport).where(
            UserReport.reporter_id == user.id, UserReport.request_id == payload.request_id
        )
    )
    if retry is not None:
        if (retry.subject, retry.subject_id) != (payload.subject, payload.subject_id):
            raise HTTPException(409, "This request id was already used for another report.")
        return report_view(retry)
    note = clean(payload.note, NOTE_LIMIT)
    property_id, reported_id = await subject_of(database, user, payload.subject, payload.subject_id)
    existing = await database.scalar(
        select(UserReport.id).where(
            UserReport.reporter_id == user.id,
            UserReport.subject == payload.subject,
            UserReport.subject_id == payload.subject_id,
            UserReport.state.in_(ACTIVE),
        )
    )
    if existing is not None:
        raise HTTPException(409, "You already reported this. We are looking at it.")
    moment = utc_now()
    recent = await database.scalar(
        select(func.count())
        .select_from(UserReport)
        .where(UserReport.reporter_id == user.id, UserReport.created_at > moment - DAY)
    )
    if recent >= DAILY_REPORTS:
        raise HTTPException(
            429, f"You can file up to {DAILY_REPORTS} reports a day. Try again tomorrow."
        )
    row = UserReport(
        reporter_id=user.id,
        request_id=payload.request_id,
        subject=payload.subject,
        subject_id=payload.subject_id,
        property_id=property_id,
        reported_id=reported_id,
        reason=payload.reason,
        note=note,
        state="open",
        version=1,
        created_at=moment,
        updated_at=moment,
    )
    database.add(row)
    await database.flush()
    report_event(database, row, user.id, "filed", moment)
    await database.flush()
    return report_view(row)


async def own_report(database, user: User, report_id, lock=False) -> UserReport:
    row = await database.get(UserReport, report_id, with_for_update=lock)
    if row is None or row.reporter_id != user.id:
        raise HTTPException(404, CASE_NOT_FOUND)
    return row


def bump(row, expected_version: int, moment) -> None:
    if expected_version != row.version:
        raise HTTPException(409, "This changed. Reload before continuing.")
    if row.version >= MAX_VERSION:
        raise HTTPException(409, "This record has changed too often.")
    row.version += 1
    row.updated_at = moment


async def withdraw(database, user: User, report_id, payload) -> ReportView:
    row = await own_report(database, user, report_id, lock=True)
    if row.state not in ACTIVE:
        raise HTTPException(409, "This report is already closed.")
    moment = utc_now()
    bump(row, payload.expected_version, moment)
    row.state = "withdrawn"
    report_event(database, row, user.id, "withdrawn", moment)
    await database.flush()
    return report_view(row)


async def mine(database, user: User) -> ReportList:
    rows = (
        await database.scalars(
            select(UserReport)
            .where(UserReport.reporter_id == user.id)
            .order_by(UserReport.created_at.desc(), UserReport.id)
            .limit(200)
        )
    ).all()
    return ReportList(items=[report_view(row) for row in rows])


# ---------------------------------------------------------------- moderation


async def case_view(database, row: UserReport, actor: User) -> CaseView:
    parent = await database.get(Property, row.property_id)
    reporter = await database.get(User, row.reporter_id)
    reported = await database.get(User, row.reported_id)
    state, _, _ = await publication.current_status(database, parent)

    async def others(column, value):
        return await database.scalar(
            select(func.count())
            .select_from(UserReport)
            .where(column == value, UserReport.state.in_(ACTIVE), UserReport.id != row.id)
        )

    events = (
        await database.scalars(
            select(UserReportEvent)
            .where(UserReportEvent.report_id == row.id)
            .order_by(UserReportEvent.sequence)
        )
    ).all()
    return CaseView(
        id=row.id,
        subject=row.subject,
        property_id=row.property_id,
        reporter_name=first_name(reporter),
        reported_name=first_name(reported),
        reported_role="owner" if row.reported_id == parent.owner_id else "tenant",
        reason=row.reason,
        note=row.note,
        state=row.state,
        resolution=row.resolution,
        assigned_to_me=row.assigned_id == actor.id,
        claimed=row.assigned_id is not None,
        publication_state=state,
        other_open_on_listing=await others(UserReport.property_id, row.property_id),
        other_open_on_person=await others(UserReport.reported_id, row.reported_id),
        version=row.version,
        created_at=row.created_at,
        events=[
            CaseEvent(
                sequence=event.sequence,
                actor="reporter" if event.actor_id == row.reporter_id else "administrator",
                action=event.action,
                detail=event.detail,
                staff_note=event.staff_note,
                created_at=event.created_at,
            )
            for event in events
        ],
    )


async def queue(database, actor: User, closed: bool) -> CaseList:
    statement = select(UserReport)
    if closed:
        statement = statement.where(UserReport.state.in_(("resolved", "withdrawn"))).order_by(
            UserReport.updated_at.desc(), UserReport.id
        )
    else:
        statement = statement.where(UserReport.state.in_(ACTIVE)).order_by(
            UserReport.created_at, UserReport.id
        )
    rows = (await database.scalars(statement.limit(200))).all()
    return CaseList(items=[await case_view(database, row, actor) for row in rows])


async def case(database, report_id, lock=False) -> UserReport:
    row = await database.get(UserReport, report_id, with_for_update=lock)
    if row is None:
        raise HTTPException(404, CASE_NOT_FOUND)
    return row


def require_handler(row: UserReport, actor: User) -> None:
    if row.state != "reviewing" or row.assigned_id != actor.id:
        raise HTTPException(409, "Take this case before acting on it, or reload the queue.")


async def claim(database, actor: User, report_id, payload) -> CaseView:
    row = await case(database, report_id, lock=True)
    if row.state != "open":
        raise HTTPException(409, "This case is no longer open. Reload the queue.")
    moment = utc_now()
    bump(row, payload.expected_version, moment)
    row.state, row.assigned_id = "reviewing", actor.id
    report_event(database, row, actor.id, "claimed", moment)
    await database.flush()
    return await case_view(database, row, actor)


async def suspend_listing(database, actor: User, report_id, payload, settings) -> CaseView:
    row = await case(database, report_id, lock=True)
    require_handler(row, actor)
    moment = utc_now()
    bump(row, payload.expected_version, moment)
    await publication.suspend(database, actor.id, row.property_id, payload.reason, settings)
    report_event(database, row, actor.id, "suspended_listing", moment, detail=payload.reason)
    await database.flush()
    parent = await database.get(Property, row.property_id)
    await notice.notify(
        database,
        parent.owner_id,
        "listing_suspended",
        f"/landlord/properties/{parent.id}/review",
        dedupe_key=f"listing_suspended:{row.id}",
    )
    return await case_view(database, row, actor)


async def resolve(database, actor: User, report_id, payload) -> CaseView:
    row = await case(database, report_id, lock=True)
    require_handler(row, actor)
    note = clean(payload.staff_note, STAFF_NOTE_LIMIT, contact_free=False) or None
    moment = utc_now()
    bump(row, payload.expected_version, moment)
    row.state, row.resolution = "resolved", payload.resolution
    report_event(database, row, actor.id, "resolved", moment, detail=payload.resolution, note=note)
    await database.flush()
    if payload.resolution != "action_taken":
        # An owner-published listing hidden while this was reviewed comes back (SRS-A-003).
        from app.services import owner_listing

        await owner_listing.restore(database, actor.id, row.property_id)
    await notice.notify(database, row.reporter_id, "report_closed", "/account/reports")
    return await case_view(database, row, actor)


# ---------------------------------------------------------------- rental outcomes


def label(row: RentalOutcome | None) -> str:
    if row is None:
        return "not_reported"
    if row.review:
        return "reviewed_" + row.review
    if row.tenant_reported_at and row.owner_reported_at:
        return "confirmed_by_both"
    if row.tenant_reported_at:
        return "tenant_reported"
    if row.owner_reported_at:
        return "owner_reported"
    return "not_reported"


async def context_of(database, user: User, context: str, context_id):
    model = ListingEnquiry if context == "enquiry" else Viewing
    row = await database.get(model, context_id)
    if row is None or user.id not in (row.tenant_id, row.owner_id):
        raise HTTPException(404, "Not found.")
    return row


def outcome_view(row: RentalOutcome | None, context, user: User) -> OutcomeView:
    role = "tenant" if user.id == context.tenant_id else "owner"
    mine_at = None
    if row is not None:
        mine_at = row.tenant_reported_at if role == "tenant" else row.owner_reported_at
    return OutcomeView(
        id=row.id if row else None,
        property_id=context.property_id,
        role=role,
        label=label(row),
        i_reported=mine_at is not None,
        locked=bool(row and row.review),
        version=row.version if row else 0,
    )


async def find_outcome(database, context, lock=False):
    statement = select(RentalOutcome).where(
        RentalOutcome.property_id == context.property_id,
        RentalOutcome.tenant_id == context.tenant_id,
    )
    if lock:
        statement = statement.with_for_update()
    return await database.scalar(statement)


async def outcome(database, user: User, context: str, context_id) -> OutcomeView:
    row = await context_of(database, user, context, context_id)
    return outcome_view(await find_outcome(database, row), row, user)


def outcome_event(database, row: RentalOutcome, actor_id, action, moment) -> None:
    database.add(
        RentalOutcomeEvent(
            outcome_id=row.id,
            sequence=row.version,
            actor_id=actor_id,
            action=action,
            created_at=moment,
        )
    )


async def report_outcome(database, user: User, payload) -> OutcomeView:
    context = await context_of(database, user, payload.context, payload.context_id)
    role = "tenant" if user.id == context.tenant_id else "owner"
    row = await find_outcome(database, context, lock=True)
    if payload.expected_version != (row.version if row else 0):
        raise HTTPException(409, "This changed. Reload before continuing.")
    if row is not None and row.review:
        raise HTTPException(409, "Our team has already reviewed this outcome.")
    field = f"{role}_reported_at"
    current = getattr(row, field) if row else None
    if (current is not None) == payload.rented:
        return outcome_view(row, context, user)
    moment = utc_now()
    if row is None:
        row = RentalOutcome(
            property_id=context.property_id,
            tenant_id=context.tenant_id,
            owner_id=context.owner_id,
            version=1,
            created_at=moment,
            updated_at=moment,
        )
        database.add(row)
        try:
            await database.flush()
        except IntegrityError as error:
            raise HTTPException(409, "This changed. Reload before continuing.") from error
    else:
        bump(row, payload.expected_version, moment)
    setattr(row, field, moment if payload.rented else None)
    outcome_event(
        database, row, user.id, f"{role}_{'reported' if payload.rented else 'retracted'}", moment
    )
    await database.flush()
    return outcome_view(row, context, user)


async def outcome_queue(database) -> StaffOutcomeList:
    rows = (
        await database.scalars(
            select(RentalOutcome)
            .where(
                RentalOutcome.review.is_(None),
                or_(
                    RentalOutcome.tenant_reported_at.is_not(None),
                    RentalOutcome.owner_reported_at.is_not(None),
                ),
            )
            .order_by(RentalOutcome.updated_at, RentalOutcome.id)
            .limit(200)
        )
    ).all()
    items = []
    for row in rows:
        tenant = await database.get(User, row.tenant_id)
        items.append(
            StaffOutcome(
                id=row.id,
                property_id=row.property_id,
                tenant_name=first_name(tenant),
                label=label(row),
                version=row.version,
                updated_at=row.updated_at,
            )
        )
    return StaffOutcomeList(items=items)


async def review_outcome(database, actor: User, outcome_id, payload) -> StaffOutcomeList:
    row = await database.get(RentalOutcome, outcome_id, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Outcome not found.")
    if row.review or not (row.tenant_reported_at or row.owner_reported_at):
        raise HTTPException(409, "This outcome is not waiting for review. Reload the list.")
    moment = utc_now()
    bump(row, payload.expected_version, moment)
    row.review = "confirmed" if payload.confirmed else "not_confirmed"
    row.reviewed_by, row.reviewed_at = actor.id, moment
    outcome_event(database, row, actor.id, "reviewed_" + row.review, moment)
    await database.flush()
    return await outcome_queue(database)


# ---------------------------------------------------------------- viewing feedback


def feedback_open(row: Viewing, moment) -> bool:
    return row.state in ("completed", "no_show") and moment <= row.starts_at + FEEDBACK_WINDOW


async def own_feedback(database, row: Viewing, author: str):
    return await database.scalar(
        select(ViewingFeedback).where(
            ViewingFeedback.viewing_id == row.id, ViewingFeedback.author == author
        )
    )


def feedback_status(row: Viewing, found, moment) -> FeedbackStatus:
    return FeedbackStatus(
        mine=(
            FeedbackView(rating=found.rating, comment=found.comment, created_at=found.created_at)
            if found
            else None
        ),
        can_give=found is None and feedback_open(row, moment),
    )


async def viewing_of(database, user: User, viewing_id, lock=False) -> tuple[Viewing, str]:
    row = await database.get(Viewing, viewing_id, with_for_update=lock)
    if row is None or user.id not in (row.tenant_id, row.owner_id):
        raise HTTPException(404, "This viewing is not available.")
    return row, ("tenant" if user.id == row.tenant_id else "owner")


async def feedback(database, user: User, viewing_id) -> FeedbackStatus:
    row, author = await viewing_of(database, user, viewing_id)
    return feedback_status(row, await own_feedback(database, row, author), utc_now())


async def give_feedback(database, user: User, viewing_id, payload) -> FeedbackStatus:
    row, author = await viewing_of(database, user, viewing_id, lock=True)
    comment = clean(payload.comment, COMMENT_LIMIT)
    moment = utc_now()
    if await own_feedback(database, row, author) is not None:
        raise HTTPException(409, "You already left feedback for this viewing.")
    if not feedback_open(row, moment):
        raise HTTPException(
            409, "Feedback opens once the viewing is recorded and closes after 30 days."
        )
    found = ViewingFeedback(
        viewing_id=row.id,
        author=author,
        author_id=user.id,
        rating=payload.rating,
        comment=comment,
        created_at=moment,
    )
    database.add(found)
    await database.flush()
    return feedback_status(row, found, moment)


async def recent_feedback(database) -> StaffFeedbackList:
    from app.services import street_facts

    rows = (
        await database.execute(
            select(ViewingFeedback, Viewing.property_id)
            .join(Viewing, Viewing.id == ViewingFeedback.viewing_id)
            .order_by(ViewingFeedback.created_at.desc(), ViewingFeedback.id)
            .limit(100)
        )
    ).all()
    return StaffFeedbackList(
        items=[
            StaffFeedback(
                viewing_id=found.viewing_id,
                property_id=property_id,
                author=found.author,
                rating=found.rating,
                comment=found.comment,
                created_at=found.created_at,
            )
            for found, property_id in rows
        ],
        disputed_answers=await street_facts.disputed_for_staff(database),
    )
