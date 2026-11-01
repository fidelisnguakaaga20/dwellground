"""Ownership, versioning and minimal private-draft audit rules."""

import json
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_security import secret_hash
from app.models.auth import User
from app.models.property import Property, PropertyEvent
from app.schemas.property import DraftDetail, DraftFields
from app.services.assignment import cancel_lifecycle as cancel_assignment
from app.services.auth import enforce_limits, require_csrf, session_factory
from app.services.evidence import withdraw_property_evidence
from app.services.lifecycle import require_ordinary
from app.services.mfa import require_permission
from app.services.photo import withdraw_property_photos
from app.services.rental import archive_property_offer
from app.services.review import archive as archive_review


async def mutation_identity(request: Request, permission: str):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), permission)
        require_ordinary(context.roles)
        return context.user.id


async def write_limits(request: Request):
    user_id = await mutation_identity(request, "properties:own")
    await enforce_limits(
        session_factory(request),
        [("property-write", str(user_id), request.app.state.settings.property_write_limit, 900)],
    )


def creation_digest(values: dict) -> str:
    return secret_hash(
        json.dumps(values, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    )


def detail(record: Property) -> DraftDetail:
    values = {name: getattr(record, name) for name in DraftFields.model_fields}
    return DraftDetail(
        **values,
        id=record.id,
        state=record.state,
        version=record.version,
        created_at=record.created_at,
        updated_at=record.updated_at,
        archived_at=record.archived_at,
    )


async def owned(database: AsyncSession, user: User, property_id: uuid.UUID) -> Property:
    record = await database.scalar(
        select(Property)
        .where(Property.id == property_id, Property.owner_id == user.id)
        .with_for_update()
    )
    if record is None:
        raise HTTPException(404, "Property draft not found.")
    return record


def check_version(record: Property, expected: int) -> None:
    if record.state != "draft" or record.version != expected:
        raise HTTPException(409, "This draft changed or is archived. Reload it before continuing.")


def event(database: AsyncSession, record: Property, user: User, action: str) -> None:
    database.add(
        PropertyEvent(
            property_id=record.id, actor_user_id=user.id, action=action, version=record.version
        )
    )


async def archive(database: AsyncSession, record: Property, user: User) -> None:
    await archive_property_offer(database, record, user)
    await withdraw_property_photos(database, record.id, user)
    await withdraw_property_evidence(database, record.id, user)
    record.state = "archived"
    record.version += 1
    record.archived_at = record.updated_at = datetime.now(UTC)
    event(database, record, user, "archived")
    await archive_review(database, record, user)
    await cancel_assignment(database, record.id, user, "property_archived")


async def archive_owned_drafts(database: AsyncSession, user: User) -> None:
    rows = (
        await database.scalars(
            select(Property)
            .where(Property.owner_id == user.id, Property.state == "draft")
            .order_by(Property.id)
            .with_for_update()
        )
    ).all()
    for record in rows:
        await archive(database, record, user)
