"""Private enquiries between a tenant and an owner, and logged contact reveals."""

import uuid

from fastapi import APIRouter, Request

from app.schemas.enquiry import (
    ContactDetail,
    ContactRequest,
    EnquiryClose,
    EnquiryDetail,
    EnquiryList,
    EnquiryRead,
    EnquiryReply,
    EnquiryStart,
    RevealList,
)
from app.services import enquiry
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(tags=["enquiries"])
ENQUIRIES = "/auth/enquiries"


async def write_quota(request, permission=None):
    """Checks the session and CSRF, then charges the per-account write limit."""
    async with session_factory(request)() as database, database.begin():
        context = await require_csrf(request, database)
        user = (
            require_permission(context, permission).user
            if permission
            else enquiry.participant(context)
        )
        user_id = user.id
    await enforce_limits(
        session_factory(request),
        [("enquiry-write", str(user_id), request.app.state.settings.enquiry_write_limit, 900)],
    )


@router.get(ENQUIRIES, response_model=EnquiryList)
async def my_enquiries(request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await enquiry.mine(database, user)


@router.post(ENQUIRIES, response_model=EnquiryDetail)
async def start_enquiry(payload: EnquiryStart, request: Request):
    await write_quota(request, enquiry.ASK)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), enquiry.ASK)
        return await enquiry.start(database, context.user, payload)


@router.get(ENQUIRIES + "/{enquiry_id}", response_model=EnquiryDetail)
async def read_enquiry(enquiry_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await enquiry.detail(database, await enquiry.owned(database, user, enquiry_id), user)


@router.post(ENQUIRIES + "/{enquiry_id}/messages", response_model=EnquiryDetail)
async def reply_to_enquiry(enquiry_id: uuid.UUID, payload: EnquiryReply, request: Request):
    await write_quota(request)
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await require_csrf(request, database))
        return await enquiry.reply(database, user, enquiry_id, payload)


@router.post(ENQUIRIES + "/{enquiry_id}/close", response_model=EnquiryDetail)
async def close_enquiry(enquiry_id: uuid.UUID, payload: EnquiryClose, request: Request):
    await write_quota(request)
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await require_csrf(request, database))
        return await enquiry.close(database, user, enquiry_id, payload.expected_version)


@router.post(ENQUIRIES + "/{enquiry_id}/read", response_model=EnquiryDetail)
async def mark_enquiry_read(enquiry_id: uuid.UUID, payload: EnquiryRead, request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await require_csrf(request, database))
        return await enquiry.mark_read(database, user, enquiry_id, payload.seen)


@router.post("/listings/{property_id}/contact", response_model=ContactDetail)
async def reveal_contact(property_id: uuid.UUID, payload: ContactRequest, request: Request):
    await write_quota(request, enquiry.ASK)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), enquiry.ASK)
        return await enquiry.reveal(database, context.user, property_id, payload.channel)


@router.get("/auth/contact-reveals", response_model=RevealList)
async def contact_reveals(request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await enquiry.reveals(database, user)
