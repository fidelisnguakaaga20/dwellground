"""Private reports, moderation cases, rental outcomes and viewing feedback (SRS 21)."""

import uuid
from typing import Literal

from fastapi import APIRouter, Request

from app.schemas.activity import ActivityList
from app.schemas.report import (
    CaseList,
    CaseView,
    FeedbackInput,
    FeedbackStatus,
    OutcomeReport,
    OutcomeReview,
    OutcomeView,
    ReportChange,
    ReportList,
    ReportResolve,
    ReportStart,
    ReportSuspend,
    ReportView,
    StaffFeedbackList,
    StaffOutcomeList,
)
from app.services import activity, enquiry, report
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(tags=["reports"])
REPORTS = "/auth/reports"
OUTCOMES = "/auth/outcomes"
MODERATION = "/auth/moderation"


async def charge(request, staff: bool):
    """Checks the session and CSRF, then charges the per-account write limit."""
    settings = request.app.state.settings
    async with session_factory(request)() as database, database.begin():
        context = await require_csrf(request, database)
        if staff:
            user_id = require_permission(context, report.MODERATE).user.id
            bucket, limit = "moderation-write", settings.auth_admin_mutation_limit
        else:
            user_id = enquiry.participant(context).id
            bucket, limit = "report-write", settings.report_write_limit
    await enforce_limits(session_factory(request), [(bucket, str(user_id), limit, 900)])


async def participant_write(request, operation):
    await charge(request, staff=False)
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await require_csrf(request, database))
        return await operation(database, user)


async def staff_write(request, operation):
    await charge(request, staff=True)
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await require_csrf(request, database), report.MODERATE)
        return await operation(database, actor.user)


async def staff_read(request, operation):
    async with session_factory(request)() as database, database.begin():
        actor = require_permission(await lookup_session(request, database), report.MODERATE)
        return await operation(database, actor.user)


@router.get(REPORTS, response_model=ReportList)
async def my_reports(request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await report.mine(database, user)


@router.post(REPORTS, response_model=ReportView)
async def file_report(payload: ReportStart, request: Request):
    return await participant_write(
        request, lambda database, user: report.file(database, user, payload)
    )


@router.post(REPORTS + "/{report_id}/withdraw", response_model=ReportView)
async def withdraw_report(report_id: uuid.UUID, payload: ReportChange, request: Request):
    return await participant_write(
        request, lambda database, user: report.withdraw(database, user, report_id, payload)
    )


@router.get(OUTCOMES + "/{context}/{context_id}", response_model=OutcomeView)
async def read_outcome(
    context: Literal["enquiry", "viewing"], context_id: uuid.UUID, request: Request
):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await report.outcome(database, user, context, context_id)


@router.post(OUTCOMES, response_model=OutcomeView)
async def report_rental_outcome(payload: OutcomeReport, request: Request):
    return await participant_write(
        request, lambda database, user: report.report_outcome(database, user, payload)
    )


@router.get("/auth/viewings/{viewing_id}/feedback", response_model=FeedbackStatus)
async def read_feedback(viewing_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await report.feedback(database, user, viewing_id)


@router.post("/auth/viewings/{viewing_id}/feedback", response_model=FeedbackStatus)
async def give_feedback(viewing_id: uuid.UUID, payload: FeedbackInput, request: Request):
    return await participant_write(
        request, lambda database, user: report.give_feedback(database, user, viewing_id, payload)
    )


@router.get(MODERATION + "/reports", response_model=CaseList)
async def moderation_queue(request: Request, closed: bool = False):
    return await staff_read(request, lambda database, user: report.queue(database, user, closed))


@router.post(MODERATION + "/reports/{report_id}/claim", response_model=CaseView)
async def claim_case(report_id: uuid.UUID, payload: ReportChange, request: Request):
    return await staff_write(
        request, lambda database, user: report.claim(database, user, report_id, payload)
    )


@router.post(MODERATION + "/reports/{report_id}/suspend-listing", response_model=CaseView)
async def suspend_reported_listing(report_id: uuid.UUID, payload: ReportSuspend, request: Request):
    settings = request.app.state.settings
    return await staff_write(
        request,
        lambda database, user: report.suspend_listing(database, user, report_id, payload, settings),
    )


@router.post(MODERATION + "/reports/{report_id}/resolve", response_model=CaseView)
async def resolve_case(report_id: uuid.UUID, payload: ReportResolve, request: Request):
    return await staff_write(
        request, lambda database, user: report.resolve(database, user, report_id, payload)
    )


@router.get(MODERATION + "/outcomes", response_model=StaffOutcomeList)
async def outcome_queue(request: Request):
    return await staff_read(request, lambda database, user: report.outcome_queue(database))


@router.post(MODERATION + "/outcomes/{outcome_id}/review", response_model=StaffOutcomeList)
async def review_outcome(outcome_id: uuid.UUID, payload: OutcomeReview, request: Request):
    return await staff_write(
        request,
        lambda database, user: report.review_outcome(database, user, outcome_id, payload),
    )


@router.get(MODERATION + "/activity", response_model=ActivityList)
async def recent_activity(request: Request):
    """Decision 225: contacts and how far they went, without names or message text."""
    return await staff_read(request, lambda database, user: activity.recent(database))


@router.get(MODERATION + "/feedback", response_model=StaffFeedbackList)
async def recent_feedback(request: Request):
    return await staff_read(request, lambda database, user: report.recent_feedback(database))
