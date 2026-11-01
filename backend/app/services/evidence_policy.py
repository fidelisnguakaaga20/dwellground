"""Serialized evidence metadata. No decision activates document or staff-file paths."""

import hashlib
import json
from datetime import UTC, datetime

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, text

from app.models.evidence_policy import EvidencePolicyHead, EvidencePolicyRevision
from app.schemas.evidence_policy import (
    EvidencePolicyDetail,
    EvidencePolicyValues,
    OwnerEvidenceStatus,
)

LOCK_KEY = 19402001
MAX_REVISIONS = 1000


def utc_now():
    return datetime.now(UTC)


async def lock(database, *, shared):
    function = "pg_advisory_xact_lock_shared" if shared else "pg_advisory_xact_lock"
    await database.execute(text(f"SELECT {function}(:key)"), {"key": LOCK_KEY})


def values(record):
    # Validate both structure and schema even when DB constraints were bypassed/corrupted.
    if not 1 <= record.version <= MAX_REVISIONS or record.previous_version != (
        record.version - 1 or None
    ):
        raise ValueError("Invalid policy revision chain.")
    return EvidencePolicyValues.model_validate(record.content)


def digest(record, previous_digest):
    payload = {
        "version": record.version,
        "previous_version": record.previous_version,
        "previous_digest": previous_digest,
        "content": record.content,
        "actor": str(record.actor_user_id),
        "created_at": record.created_at.astimezone(UTC).isoformat(),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


async def checked_history(database):
    await lock(database, shared=True)
    rows = list(
        (
            await database.scalars(
                select(EvidencePolicyRevision)
                .order_by(EvidencePolicyRevision.version)
                .limit(MAX_REVISIONS + 1)
            )
        ).all()
    )
    head = await database.get(EvidencePolicyHead, 1, populate_existing=True)
    previous = None
    try:
        for index, row in enumerate(rows, 1):
            values(row)
            if row.version != index or row.digest != digest(
                row, previous.digest if previous else None
            ):
                raise ValueError("Changed policy history.")
            previous = row
        if (head.version if head else 0) != (rows[-1].version if rows else 0):
            raise ValueError("Missing or changed policy head.")
    except ValidationError, ValueError:
        raise HTTPException(409, "Evidence policy history needs administrator attention.") from None
    return rows


async def current(database):
    rows = await checked_history(database)
    return rows[-1] if rows else None


def effective(decision, now):
    if decision is None:
        return "unknown"
    if decision.state != "recorded":
        return decision.state
    if now < decision.valid_from:
        return "scheduled"
    return "recorded" if now < decision.valid_until else "expired"


def detail(record, *, now=None):
    now = now or utc_now()
    decision = values(record) if record else None
    return EvidencePolicyDetail(
        version=record.version if record else 0,
        decision=decision,
        effective_state=effective(decision, now),
        server_time=now,
        recorded_at=record.created_at if record else None,
    )


async def save(database, actor, payload):
    # Actor identity is locked by authentication first. No owner/property/pilot locks here.
    await lock(database, shared=False)
    old = await current(database)
    version = old.version if old else 0
    if payload.expected_version != version:
        raise HTTPException(409, "This policy changed. Reload before recording another revision.")
    if version >= MAX_REVISIONS:
        raise HTTPException(409, "Policy revision limit reached; retain history for review.")
    decision = EvidencePolicyValues.model_validate(payload.model_dump(exclude={"expected_version"}))
    now = utc_now()  # After awaited locks/reads; never extend expired metadata during a wait.
    if decision.state == "recorded" and decision.valid_until <= now:
        raise HTTPException(422, "Record a future policy deadline.")
    if decision.state == "withdrawn" and old is None:
        raise HTTPException(409, "There is no evidence policy metadata to withdraw.")
    row = EvidencePolicyRevision(
        version=version + 1,
        previous_version=version or None,
        content=decision.model_dump(mode="json"),
        actor_user_id=actor.id,
        created_at=now,
    )
    row.digest = digest(row, old.digest if old else None)
    database.add(row)
    await database.flush()
    head = await database.get(EvidencePolicyHead, 1)
    if head is None:
        database.add(EvidencePolicyHead(id=1, version=row.version))
    else:
        head.version = row.version
    await database.flush()
    return detail(row)


def owner_status(record):
    view = detail(record)
    return OwnerEvidenceStatus(
        policy_version=view.version, policy_state=view.effective_state, server_time=view.server_time
    )


async def history_findings(database):
    try:
        await checked_history(database)
    except HTTPException:
        return 1
    return 0
