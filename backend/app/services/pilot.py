"""Versioned operating decisions with no evidence or publication permission."""

import hashlib
import json
from datetime import UTC, datetime

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select, text

from app.models.geography import GeographyNode
from app.models.pilot import PilotHead, PilotRevision
from app.schemas.pilot import CoverageDetail, PilotDetail, PilotValues

# Transaction-scoped, database-local registry lock: writers never lock owners.
# Review/owner reads acquire shared after existing identity/property locks.
LOCK_KEY = 19401901
EXTERNAL_FIELDS = {"region_id", "neighborhood_ids"}


def utc_now():
    return datetime.now(UTC)


async def lock(database, *, shared):
    function = "pg_advisory_xact_lock_shared" if shared else "pg_advisory_xact_lock"
    await database.execute(text(f"SELECT {function}(:key)"), {"key": LOCK_KEY})


def values(record):
    if (
        record.version < 1
        or (record.version == 1 and record.previous_version is not None)
        or (record.version > 1 and record.previous_version != record.version - 1)
        or (record.second_area_id is not None and record.first_area_id is None)
        or (record.first_area_id is not None and record.region_id is None)
    ):
        raise ValueError("Incomplete decision revision or structured area dependency.")
    return PilotValues.model_validate(
        {
            **record.content,
            "region_id": record.region_id,
            "neighborhood_ids": [
                value
                for value in (record.first_area_id, record.second_area_id)
                if value is not None
            ],
        }
    )


def digest(record, previous_digest):
    payload = {
        "version": record.version,
        "previous_version": record.previous_version,
        "previous_digest": previous_digest,
        "region_id": str(record.region_id) if record.region_id else None,
        "areas": [
            str(value) if value else None for value in (record.first_area_id, record.second_area_id)
        ],
        "content": record.content,
        "actor": str(record.actor_user_id),
        "created_at": record.created_at.astimezone(UTC).isoformat(),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


async def validate_places(database, decision):
    if decision.region_id is not None:
        region = await database.get(GeographyNode, decision.region_id)
        if region is None or region.kind != "region":
            raise ValueError("Choose a structured FCT/region entry.")
    for area_id in decision.neighborhood_ids:
        area = await database.get(GeographyNode, area_id)
        if area is None or area.kind != "neighborhood":
            raise ValueError("Choose neighborhood entries, not estates or free-text names.")
        parent = await database.get(GeographyNode, area.parent_id)
        if parent is not None and parent.kind == "administrative_unit":
            parent = await database.get(GeographyNode, parent.parent_id)
        if parent is None or parent.kind != "region" or parent.id != decision.region_id:
            raise ValueError(
                "Both neighborhoods must belong to the explicitly selected FCT/region."
            )


async def current(database):
    await lock(database, shared=True)
    head = await database.get(PilotHead, 1)
    newest = await database.scalar(select(func.max(PilotRevision.version)))
    if head is not None and head.version != newest:
        raise HTTPException(409, "Pilot decision history needs administrator attention.")
    if head is None:
        # An orphan revision is corruption, not a new unknown/empty registry.
        if await database.scalar(select(PilotRevision.version).limit(1)) is not None:
            raise HTTPException(409, "Pilot decision history needs administrator attention.")
        return None
    record = await database.get(PilotRevision, head.version)
    previous = (
        await database.get(PilotRevision, record.previous_version)
        if record and record.previous_version
        else None
    )
    try:
        if record is None or (record.previous_version and previous is None):
            raise ValueError("Missing revision.")
        decision = values(record)
        await validate_places(database, decision)
        if record.digest != digest(record, previous.digest if previous else None):
            raise ValueError("Changed decision.")
    except ValidationError, ValueError:
        raise HTTPException(409, "Pilot decision history needs administrator attention.") from None
    return record


def effective(decision, now):
    if decision is None:
        return "unknown"
    if decision.state != "approved":
        return decision.state
    if now < decision.valid_from:
        return "scheduled"
    return "approved" if now < decision.valid_until else "expired"


def detail(record, now=None):
    decision = values(record) if record else None
    now = now or utc_now()
    return PilotDetail(
        version=record.version if record else 0,
        decision=decision,
        effective_state=effective(decision, now),
        server_time=now,
        recorded_at=record.created_at if record else None,
    )


async def save(database, actor, payload):
    await lock(database, shared=False)
    head = await database.get(PilotHead, 1)
    version = head.version if head else 0
    if payload.expected_version != version:
        raise HTTPException(
            409, "The pilot decision changed. Reload before recording another decision."
        )
    if version >= 1000000:
        raise HTTPException(
            409, "Pilot revision limit reached; retain history for administrator review."
        )
    # Also validate existing history while holding the exclusive lock.
    old = await current(database)
    decision = PilotValues.model_validate(payload.model_dump(exclude={"expected_version"}))
    try:
        await validate_places(database, decision)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    now = utc_now()  # after awaited reads; a slow read cannot extend a deadline
    if decision.state == "approved" and decision.valid_until <= now:
        raise HTTPException(
            422, "Record a future decision deadline; expired approvals cannot be renewed silently."
        )
    if decision.state == "withdrawn" and old is None:
        raise HTTPException(409, "There is no pilot decision to withdraw.")
    areas = decision.neighborhood_ids
    record = PilotRevision(
        version=version + 1,
        previous_version=version or None,
        region_id=decision.region_id,
        first_area_id=areas[0] if areas else None,
        second_area_id=areas[1] if len(areas) > 1 else None,
        content=decision.model_dump(mode="json", exclude=EXTERNAL_FIELDS),
        actor_user_id=actor.id,
        created_at=now,
    )
    record.digest = digest(record, old.digest if old else None)
    database.add(record)
    await database.flush()
    if head is None:
        database.add(PilotHead(id=1, version=record.version))
    else:
        head.version = record.version
    await database.flush()
    return detail(record)


def coverage_reason(decision, node_id, node_kind, node_parent_id, property_type, now):
    """Whether a listing in this place and of this type is inside the pilot now.

    The public listing index applies the same rule as SQL (``public_listing.covered``).
    """
    area_id = (
        node_id
        if node_kind == "neighborhood"
        else (
            node_parent_id
            if node_kind == "locality" and decision and decision.include_localities
            else None
        )
    )
    state = effective(decision, now)
    if state != "approved":
        return state
    if node_id is None:
        return "area_unknown"
    if area_id not in decision.neighborhood_ids:
        return "outside_coverage"
    if property_type not in decision.property_types:
        return "unsupported_type"
    return "supported"


async def coverage(database, parent, location, record):
    decision = values(record) if record else None
    # All awaited location reads precede the final time evaluation.
    selected = (
        await database.get(GeographyNode, location.node_id)
        if location and location.node_id
        else None
    )
    now = utc_now()
    reason = coverage_reason(
        decision,
        selected.id if selected else None,
        selected.kind if selected else None,
        selected.parent_id if selected else None,
        parent.property_type,
        now,
    )
    return CoverageDetail(
        version=record.version if record else 0,
        supported=reason == "supported",
        reason=reason,
        server_time=now,
        valid_until=decision.valid_until if decision else None,
    )


async def history_findings(database):
    """Recovery check of the complete retained chain; never prints content."""
    records = list(
        (await database.scalars(select(PilotRevision).order_by(PilotRevision.version))).all()
    )
    head = await database.get(PilotHead, 1)
    findings, previous = 0, None
    for index, record in enumerate(records, 1):
        try:
            decision = values(record)
            await validate_places(database, decision)
            if (
                record.version != index
                or record.previous_version != (index - 1 or None)
                or record.digest != digest(record, previous.digest if previous else None)
            ):
                findings += 1
        except ValidationError, ValueError:
            findings += 1
        previous = record
    if (head.version if head else 0) != (records[-1].version if records else 0):
        findings += 1
    return findings
