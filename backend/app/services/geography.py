"""Internal provisional catalog and version-bound owner choices."""

from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from app.models.geography import GeographyNode, PropertyLocationEvent
from app.schemas.geography import LocationDetail, NodeDetail

PARENTS = {
    "country": {None},
    "region": {"country"},
    "administrative_unit": {"region"},
    "neighborhood": {"region", "administrative_unit"},
    "locality": {"neighborhood"},
}


def node_detail(node):
    return NodeDetail(id=node.id, parent_id=node.parent_id, kind=node.kind, label=node.label)


async def path(database, node_id):
    result = []
    while node_id is not None:
        if len(result) >= 5:
            raise HTTPException(409, "The provisional catalog needs administrator attention.")
        node = await database.get(GeographyNode, node_id)
        if node is None:
            raise HTTPException(404, "Catalog place not found.")
        result.append(node_detail(node))
        node_id = node.parent_id
    return list(reversed(result))


async def create_node(database, actor, payload, now):
    parent = await database.get(GeographyNode, payload.parent_id) if payload.parent_id else None
    if payload.parent_id is not None and parent is None:
        raise HTTPException(404, "Catalog parent not found.")
    parent_kind = parent.kind if parent else None
    if parent_kind not in PARENTS[payload.kind]:
        raise HTTPException(422, "Choose the appropriate parent type for this place.")
    values = dict(
        id=payload.request_id,
        parent_id=payload.parent_id,
        parent_kind=parent_kind,
        kind=payload.kind,
        label=payload.label,
        label_key=payload.label.casefold(),
        actor_user_id=actor.id,
        created_at=now,
    )
    await database.execute(insert(GeographyNode).values(**values).on_conflict_do_nothing())
    node = await database.get(GeographyNode, payload.request_id)
    if node is None or any(
        getattr(node, name) != values[name] for name in ("parent_id", "kind", "label_key")
    ):
        raise HTTPException(
            409, "This place or retry reference already exists. Reload the catalog."
        )
    return node_detail(node)


async def location_detail(database, parent, record):
    return LocationDetail(
        property_id=parent.id,
        node_id=record.node_id if record else None,
        path=await path(database, record.node_id) if record else [],
        version=record.version if record else 0,
        property_version=parent.version,
        updated_at=record.updated_at if record else None,
        can_update=parent.state == "draft",
    )


def record_event(database, parent, record, actor):
    database.add(
        PropertyLocationEvent(
            property_id=parent.id,
            actor_user_id=actor.id,
            version=record.version,
            property_version=parent.version,
            created_at=record.updated_at,
        )
    )
