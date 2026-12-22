"""The account holder's own data, as a downloadable file (F29 first delivery).

Contains only what belongs to or was written by the account, or a conversation it
took part in. Never: reports about the account (SRS 21), other people's contact
details, staff notes, password data, tokens or authenticator secrets.
"""

from datetime import UTC, datetime

from sqlalchemy import or_, select

from app.models.auth import (
    AccountLifecycleEvent,
    AuthAuditLog,
    ExternalIdentity,
    User,
    UserRole,
)
from app.models.enquiry import EnquiryMessage, ListingEnquiry
from app.models.house_alert import HouseAlert
from app.models.notice import Notice, NotificationPreference
from app.models.property import Property
from app.models.report import UserReport, ViewingFeedback
from app.models.saved_listing import SavedListing
from app.models.stay_demand import StayDemandAnswer
from app.models.street_facts import FACTS, StreetFactCheck, StreetFacts
from app.models.viewing import Viewing

LIMIT = 1000


def stamp(value):
    return value.isoformat() if value is not None else None


async def rows(database, statement):
    return (await database.scalars(statement.limit(LIMIT))).all()


def short_stay(row):
    if row is None:
        return None
    return {
        "answer": row.answer,
        "answered_at": stamp(row.answered_at),
        "changed_at": stamp(row.changed_at),
    }


async def export(database, user: User) -> dict:
    roles = (await database.scalars(select(UserRole.role).where(UserRole.user_id == user.id))).all()
    preference = await database.get(NotificationPreference, user.id)
    enquiries = await rows(
        database,
        select(ListingEnquiry)
        .where(or_(ListingEnquiry.tenant_id == user.id, ListingEnquiry.owner_id == user.id))
        .order_by(ListingEnquiry.created_at),
    )
    conversation = []
    for enquiry in enquiries:
        side = "tenant" if enquiry.tenant_id == user.id else "owner"
        messages = await rows(
            database,
            select(EnquiryMessage)
            .where(EnquiryMessage.enquiry_id == enquiry.id)
            .order_by(EnquiryMessage.sequence),
        )
        conversation.append(
            {
                "id": str(enquiry.id),
                "listing_id": str(enquiry.property_id),
                "your_side": side,
                "state": enquiry.state,
                "created_at": stamp(enquiry.created_at),
                "messages": [
                    {
                        "from": "you" if message.author == side else "the other person",
                        "text": message.body,
                        "sent_at": stamp(message.created_at),
                    }
                    for message in messages
                ],
            }
        )
    return {
        "format": "dwellground-personal-data-1",
        "created_at": stamp(datetime.now(UTC)),
        "account": {
            "id": str(user.id),
            "full_name": user.full_name,
            "email": user.email,
            "email_confirmed_at": stamp(user.email_verified_at),
            "verified_phone": user.verified_phone,
            "status": user.status,
            "roles": sorted(roles),
            "created_at": stamp(user.created_at),
        },
        "google_sign_in": [
            {"google_email": item.email_at_link, "connected_at": stamp(item.linked_at)}
            for item in await rows(
                database, select(ExternalIdentity).where(ExternalIdentity.user_id == user.id)
            )
        ],
        "notification_settings": (
            {"email": preference.email, "sms": preference.sms} if preference else None
        ),
        "notices": [
            {
                "kind": item.kind,
                "created_at": stamp(item.created_at),
                "read_at": stamp(item.read_at),
            }
            for item in await rows(
                database,
                select(Notice).where(Notice.user_id == user.id).order_by(Notice.created_at),
            )
        ],
        "saved_listings": [
            {"listing_id": str(item.property_id), "saved_at": stamp(item.created_at)}
            for item in await rows(
                database,
                select(SavedListing)
                .where(SavedListing.user_id == user.id)
                .order_by(SavedListing.created_at),
            )
        ],
        "house_alerts": [
            {
                "area_id": str(item.area_id) if item.area_id else None,
                "property_type": item.property_type,
                "max_annual_rent_kobo": item.max_annual_rent_kobo,
                "created_at": stamp(item.created_at),
                "expires_at": stamp(item.expires_at),
            }
            for item in await rows(
                database,
                select(HouseAlert)
                .where(HouseAlert.user_id == user.id)
                .order_by(HouseAlert.created_at),
            )
        ],
        "short_stay_question": short_stay(await database.get(StayDemandAnswer, user.id)),
        "properties": [
            {
                "id": str(item.id),
                "label": item.label,
                "property_type": item.property_type,
                "bedrooms": item.bedrooms,
                "bathrooms": item.bathrooms,
                "furnishing": item.furnishing,
                "area_description": item.area_description,
                "description": item.description,
                "private_address": item.private_address,
                "state": item.state,
                "created_at": stamp(item.created_at),
                "archived_at": stamp(item.archived_at),
            }
            for item in await rows(
                database,
                select(Property).where(Property.owner_id == user.id).order_by(Property.created_at),
            )
        ],
        "enquiries": conversation,
        "viewings": [
            {
                "id": str(item.id),
                "listing_id": str(item.property_id),
                "your_side": "tenant" if item.tenant_id == user.id else "owner",
                "state": item.state,
                "starts_at": stamp(item.starts_at),
                "created_at": stamp(item.created_at),
            }
            for item in await rows(
                database,
                select(Viewing)
                .where(or_(Viewing.tenant_id == user.id, Viewing.owner_id == user.id))
                .order_by(Viewing.created_at),
            )
        ],
        "reports_you_made": [
            {
                "about": item.subject,
                "reason": item.reason,
                "note": item.note,
                "state": item.state,
                "created_at": stamp(item.created_at),
            }
            for item in await rows(
                database,
                select(UserReport)
                .where(UserReport.reporter_id == user.id)
                .order_by(UserReport.created_at),
            )
        ],
        "feedback_you_wrote": [
            {
                "viewing_id": str(item.viewing_id),
                "rating": item.rating,
                "comment": item.comment,
                "created_at": stamp(item.created_at),
            }
            for item in await rows(
                database,
                select(ViewingFeedback)
                .where(ViewingFeedback.author_id == user.id)
                .order_by(ViewingFeedback.created_at),
            )
        ],
        # SRS-A-004: the owner's street answers and this renter's checks of others' answers.
        "street_answers_you_gave": [
            {
                "listing_id": str(item.property_id),
                **{name: getattr(item, name) for name in FACTS},
                "updated_at": stamp(item.updated_at),
            }
            for item in await rows(
                database,
                select(StreetFacts)
                .join(Property, Property.id == StreetFacts.property_id)
                .where(Property.owner_id == user.id)
                .order_by(StreetFacts.updated_at),
            )
        ],
        "street_answers_you_checked": [
            {
                "listing_id": str(item.property_id),
                "question": item.fact,
                "owner_answer": item.answer,
                "you_said_right": item.agrees,
                "created_at": stamp(item.created_at),
            }
            for item in await rows(
                database,
                select(StreetFactCheck)
                .where(StreetFactCheck.user_id == user.id)
                .order_by(StreetFactCheck.created_at),
            )
        ],
        "sign_in_history": [
            {"action": item.action, "at": stamp(item.created_at)}
            for item in await rows(
                database,
                select(AuthAuditLog)
                .where(AuthAuditLog.user_id == user.id)
                .order_by(AuthAuditLog.created_at.desc()),
            )
        ],
        "account_events": [
            {"action": item.action, "at": stamp(item.created_at)}
            for item in await rows(
                database,
                select(AccountLifecycleEvent)
                .where(AccountLifecycleEvent.user_id == user.id)
                .order_by(AccountLifecycleEvent.version),
            )
        ],
    }
