"""Authenticated provisional geography; no public or coverage approval operations."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import select

from app.core.permissions import permissions_for
from app.models.geography import GeographyNode, PropertyLocation
from app.schemas.geography import LocationDetail, LocationSave, NodeCreate, NodeDetail, NodePage
from app.services import geography
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import event, owned, write_limits

router = APIRouter(tags=["provisional geography"])
CATALOG = "/auth/geography"


def reader(context):
    permission = (
        "properties:own"
        if context and "properties:own" in permissions_for(context.roles)
        else "geography:manage"
    )
    return require_permission(context, permission)


@router.get(CATALOG, response_model=NodePage)
async def catalog(
    request: Request,
    parent_id: uuid.UUID | None = None,
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=100),
):
    async with session_factory(request)() as database, database.begin():
        context = reader(await lookup_session(request, database))
        chain = await geography.path(database, parent_id)
        rows = list(
            (
                await database.scalars(
                    select(GeographyNode)
                    .where(GeographyNode.parent_id == parent_id)
                    .order_by(GeographyNode.label_key, GeographyNode.id)
                    .offset((page - 1) * page_size)
                    .limit(page_size + 1)
                )
            ).all()
        )
        return NodePage(
            items=[geography.node_detail(row) for row in rows[:page_size]],
            path=chain,
            page=page,
            has_more=len(rows) > page_size,
            can_manage="geography:manage" in permissions_for(context.roles),
        )


@router.post(CATALOG, response_model=NodeDetail)
async def add_place(payload: NodeCreate, request: Request):
    factory = session_factory(request)
    async with factory() as database, database.begin():
        actor_id = require_permission(
            await require_csrf(request, database), "geography:manage"
        ).user.id
    await enforce_limits(
        factory,
        [
            (
                "geography-write-actor",
                str(actor_id),
                request.app.state.settings.auth_admin_mutation_limit,
                900,
            )
        ],
    )
    async with factory() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "geography:manage")
        return await geography.create_node(database, context.user, payload, datetime.now(UTC))


@router.get("/landlord/properties/{property_id}/location", response_model=LocationDetail)
async def read_location(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        record = await database.get(PropertyLocation, parent.id, with_for_update=True)
        return await geography.location_detail(database, parent, record)


@router.post("/landlord/properties/{property_id}/location", response_model=LocationDetail)
async def save_location(property_id: uuid.UUID, payload: LocationSave, request: Request):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        record = await database.get(PropertyLocation, parent.id, with_for_update=True)
        if (
            parent.state != "draft"
            or parent.version != payload.expected_property_version
            or payload.expected_version != (record.version if record else 0)
        ):
            raise HTTPException(
                409, "This location or property changed or is archived. Reload before saving."
            )
        if payload.node_id is not None:
            node = await database.get(GeographyNode, payload.node_id)
            if node is None:
                raise HTTPException(404, "Catalog place not found.")
            if node.kind not in {"neighborhood", "locality"}:
                raise HTTPException(
                    422, "Select a neighborhood or estate/locality, or leave unknown."
                )
        if record is None:
            record = PropertyLocation(property_id=parent.id, version=1)
            database.add(record)
        else:
            record.version += 1
        record.node_id = payload.node_id
        record.node_kind = node.kind if payload.node_id is not None else None
        record.updated_at = parent.updated_at = datetime.now(UTC)
        parent.version += 1
        event(database, parent, context.user, "updated")
        await database.flush()
        geography.record_event(database, parent, record, context.user)
        await database.flush()
        return await geography.location_detail(database, parent, record)
