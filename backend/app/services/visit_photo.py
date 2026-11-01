"""Exact-appointment photo permission and quarantine, without processing or readers."""

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.models.evidence_policy import EvidencePolicyRevision
from app.models.field_visit import FieldVisitEvent, FieldVisitSchedule
from app.models.property import Property
from app.models.visit_photo import (
    VisitPhoto,
    VisitPhotoConsent,
    VisitPhotoConsentEvent,
    VisitPhotoEvent,
)
from app.schemas.visit_photo import CollectionDetail, PhotoDetail
from app.services import evidence, evidence_policy, field_visit
from app.services.evidence_access import digest

MAX_RETAINED = 24
MAX_SELECTED = 12
CONSENT_FIELDS = (
    "property_id",
    "version",
    "visit_version",
    "policy_version",
    "policy_digest",
    "owner_id",
    "verifier_id",
    "actor_id",
    "action",
    "created_at",
    "previous_digest",
)
PHOTO_FIELDS = (
    "id",
    "property_id",
    "request_id",
    "consent_version",
    "source_digest",
    "byte_size",
    "document_format",
    "width",
    "height",
    "content_digest",
    "created_at",
)


def now():
    return datetime.now(UTC)


def consent_digest(event):
    return digest({key: getattr(event, key) for key in CONSENT_FIELDS})


async def source(database, event):
    visit = await database.scalar(
        select(FieldVisitEvent).where(
            FieldVisitEvent.property_id == event.property_id,
            FieldVisitEvent.version == event.visit_version,
        )
    )
    policy = await database.get(EvidencePolicyRevision, event.policy_version)
    parent = await database.get(Property, event.property_id)
    head = await database.get(FieldVisitSchedule, event.property_id)
    if head:
        await field_visit.history(database, head)
    values = evidence_policy.values(policy) if policy else None
    rule = (
        next((r for r in values.rules if r.category == "visit_evidence"), None) if values else None
    )
    if not (
        parent
        and head
        and visit
        and visit.action == "consented"
        and policy
        and values
        and values.state == "recorded"
        and rule
        and "property_verifier" in rule.reviewer_roles
        and policy.digest == event.policy_digest
        and parent.owner_id == visit.owner_id == event.owner_id
        and visit.verifier_id == event.verifier_id
        and event.owner_id != event.verifier_id
    ):
        raise HTTPException(503, "Visit-photo source history is unavailable.")
    return visit, policy, rule


async def history(database, head):
    events = list(
        (
            await database.scalars(
                select(VisitPhotoConsentEvent)
                .where(VisitPhotoConsentEvent.property_id == head.property_id)
                .order_by(VisitPhotoConsentEvent.version)
                .limit(257)
            )
        ).all()
    )
    if not events or len(events) != head.version or len(events) > 256:
        raise HTTPException(503, "Visit-photo consent history is unavailable.")
    previous = None
    for number, event in enumerate(events, 1):
        visit, policy, _ = await source(database, event)
        values = evidence_policy.values(policy)
        valid = (
            event.version == number
            and event.digest == consent_digest(event)
            and event.previous_digest == (previous.digest if previous else None)
            and (number < 256 or event.action == "cancelled")
            and (previous is None or previous.created_at <= event.created_at)
        )
        if event.action == "permitted":
            valid = (
                valid
                and event.actor_id == event.owner_id
                and visit.created_at <= event.created_at < visit.ends_at
                and values.valid_from <= event.created_at < values.valid_until
            )
        else:
            valid = (
                valid
                and previous is not None
                and previous.action == "permitted"
                and all(
                    getattr(event, key) == getattr(previous, key)
                    for key in (
                        "visit_version",
                        "policy_version",
                        "policy_digest",
                        "owner_id",
                        "verifier_id",
                    )
                )
            )
            valid = valid and (
                event.action == "cancelled"
                or event.action == "withdrawn"
                and event.actor_id == event.owner_id
            )
        if not valid:
            raise HTTPException(503, "Visit-photo consent history is unavailable.")
        previous = event
    if previous.digest != head.digest:
        raise HTTPException(503, "Visit-photo consent history is unavailable.")
    return previous


def photo_digest(row, event):
    return digest(
        [
            {key: getattr(row, key) for key in PHOTO_FIELDS},
            event.version,
            event.actor_id,
            event.action,
            event.created_at,
            event.previous_digest,
        ]
    )


async def photo_history(database, row):
    consent = await database.scalar(
        select(VisitPhotoConsentEvent).where(
            VisitPhotoConsentEvent.property_id == row.property_id,
            VisitPhotoConsentEvent.version == row.consent_version,
        )
    )
    if not consent or consent.action != "permitted":
        raise HTTPException(503, "Visit-photo history is unavailable.")
    visit, policy, rule = await source(database, consent)
    events = list(
        (
            await database.scalars(
                select(VisitPhotoEvent)
                .where(VisitPhotoEvent.photo_id == row.id)
                .order_by(VisitPhotoEvent.version)
            )
        ).all()
    )
    valid = (
        len(events) == row.version
        and 1 <= row.version <= 2
        and row.source_digest == digest([consent.digest, visit.digest, policy.digest])
        and max(consent.created_at, visit.starts_at)
        <= row.created_at
        < min(
            visit.ends_at,
            evidence_policy.values(policy).valid_until,
            row.created_at + timedelta(days=rule.raw_retention_days),
        )
    )
    previous = None
    for number, event in enumerate(events, 1):
        valid = (
            valid
            and event.version == number
            and event.digest == photo_digest(row, event)
            and event.previous_digest == (previous.digest if previous else None)
            and event.created_at >= (previous.created_at if previous else row.created_at)
        )
        if number == 1:
            valid = (
                valid
                and event.action == "uploaded"
                and event.actor_id == consent.verifier_id
                and event.created_at == row.created_at
            )
        else:
            valid = (
                valid
                and event.action == row.state
                and event.action in {"removed", "withdrawn"}
                and event.created_at == row.withdrawn_at
            )
            if event.action == "removed":
                valid = valid and event.actor_id == consent.verifier_id
        previous = event
    if row.state == "quarantined":
        valid = valid and row.version == 1
    else:
        valid = valid and row.version == 2
    if not valid:
        raise HTTPException(503, "Visit-photo history is unavailable.")
    return events, consent


async def append_consent(database, property_id, head, actor_id, action, values):
    number = head.version + 1 if head else 1
    if number > (256 if action in {"withdrawn", "cancelled"} else 255):
        raise HTTPException(409, "Visit-photo consent history is full.")
    # The reserved final slot is also available for explicit owner withdrawal.
    if number == 256 and action == "withdrawn":
        action = "cancelled"
    event = VisitPhotoConsentEvent(
        property_id=property_id,
        version=number,
        actor_id=actor_id,
        action=action,
        created_at=now(),
        previous_digest=head.digest if head else None,
        **values,
    )
    event.digest = consent_digest(event)
    if head is None:
        head = VisitPhotoConsent(property_id=property_id, version=number, digest=event.digest)
        database.add(head)
    else:
        head.version, head.digest = number, event.digest
    await database.flush()
    database.add(event)
    await database.flush()
    return event


async def append_photo(database, row, actor_id, action):
    event = VisitPhotoEvent(
        photo_id=row.id,
        version=row.version,
        actor_id=actor_id,
        action=action,
        created_at=row.created_at,
        previous_digest=None,
    )
    event.digest = photo_digest(row, event)
    database.add(event)
    await database.flush()
    from app.services.visit_photo_scan import enqueue

    await enqueue(database, row)
    await database.flush()


async def end_photo(database, row, actor_id, action):
    events, _ = await photo_history(database, row)
    from app.services.visit_photo_scan import cancel

    await cancel(database, row)
    from app.services.visit_photo_render import cancel as cancel_render

    await cancel_render(database, row)
    from app.services.visit_photo_access import cancel_photo

    await cancel_photo(database, row)
    row.state, row.version, row.withdrawn_at = action, 2, now()
    event = VisitPhotoEvent(
        photo_id=row.id,
        version=2,
        actor_id=actor_id,
        action=action,
        created_at=row.withdrawn_at,
        previous_digest=events[-1].digest,
    )
    event.digest = photo_digest(row, event)
    database.add(event)
    await database.flush()


async def withdraw_photos(database, property_id, actor_id):
    for row in (
        await database.scalars(
            select(VisitPhoto)
            .where(VisitPhoto.property_id == property_id, VisitPhoto.state == "quarantined")
            .order_by(VisitPhoto.id)
            .with_for_update()
        )
    ).all():
        await end_photo(database, row, actor_id, "withdrawn")


async def cancel_lifecycle(database, property_id, actor_id):
    head = await database.get(
        VisitPhotoConsent, property_id, with_for_update=True, populate_existing=True
    )
    if head:
        last = await history(database, head)
        if last.action == "permitted":
            await append_consent(
                database,
                property_id,
                head,
                actor_id,
                "cancelled",
                {
                    key: getattr(last, key)
                    for key in (
                        "visit_version",
                        "policy_version",
                        "policy_digest",
                        "owner_id",
                        "verifier_id",
                    )
                },
            )
    await withdraw_photos(database, property_id, actor_id)


async def load(database, actor, property_id, settings, owner_view):
    visit, _, appointment, owner, duty = await field_visit.load(
        database, actor.user, property_id, settings, owner_view
    )
    head = await database.get(
        VisitPhotoConsent, property_id, with_for_update=True, populate_existing=True
    )
    last = await history(database, head) if head else None
    policy = await evidence_policy.current(database)
    values = evidence_policy.values(policy) if policy else None
    rule = (
        next((r for r in values.rules if r.category == "visit_evidence"), None) if values else None
    )
    mode = bool(
        settings.visit_photos_synthetic
        and visit.synthetic_mode
        and await evidence.synthetic_runtime(database, settings)
    )
    permitted = bool(
        mode
        and visit.effective_state == "consented"
        and appointment
        and evidence.policy_current(policy)
        and rule
        and "property_verifier" in rule.reviewer_roles
    )
    deadline = (
        min(visit.ends_at, visit.deadline, values.valid_until, actor.record.expires_at)
        if permitted
        else None
    )
    if permitted and not owner_view:
        deadline = min(
            deadline,
            actor.record.created_at + timedelta(hours=12),
            actor.record.last_seen_at + timedelta(minutes=15),
            actor.record.last_seen_at + timedelta(seconds=actor.record.idle_timeout_seconds),
        )
    bound = bool(
        permitted
        and last
        and last.action == "permitted"
        and last.visit_version == visit.version
        and last.policy_version == policy.version
        and last.policy_digest == policy.digest
    )
    rows = list(
        (
            await database.scalars(
                select(VisitPhoto)
                .where(VisitPhoto.property_id == property_id)
                .order_by(VisitPhoto.created_at, VisitPhoto.id)
                .limit(MAX_RETAINED + 1)
            )
        ).all()
    )
    if len(rows) > MAX_RETAINED:
        raise HTTPException(503, "Visit-photo history exceeds its bound.")
    histories = [await photo_history(database, row) for row in rows]
    timestamp = now()
    eligible = bool(bound and timestamp < deadline)
    from app.services.visit_photo_render import status as render_status
    from app.services.visit_photo_scan import status as scan_status

    items = [
        PhotoDetail(
            id=row.id,
            version=row.version,
            consent_version=row.consent_version,
            state=row.state,
            byte_size=row.byte_size,
            document_format=row.document_format,
            created_at=row.created_at,
            scan_state=await scan_status(database, row, visit, last, policy, mode, settings),
            preparation_state=await render_status(
                database, row, visit, last, policy, mode, settings
            ),
            source_current=bool(
                eligible and row.consent_version == last.version and row.state == "quarantined"
            ),
            can_remove=bool(
                not owner_view
                and row.state == "quarantined"
                and proof[1].verifier_id == actor.user.id
            ),
        )
        for row, proof in zip(rows, histories, strict=True)
    ]
    response = CollectionDetail(
        property_id=property_id,
        version=head.version if head else 0,
        visit_version=visit.version,
        policy_version=policy.version if policy else 0,
        state=last.action if last else "not_permitted",
        effective_state=("permitted" if eligible else "stale")
        if last and last.action == "permitted"
        else last.action
        if last
        else "not_permitted",
        starts_at=visit.starts_at,
        ends_at=visit.ends_at,
        server_time=timestamp,
        deadline=deadline,
        can_permit=bool(
            owner_view
            and permitted
            and timestamp < deadline
            and (not head or head.version < 255)
            and not eligible
        ),
        can_withdraw=bool(
            owner_view and last and last.action == "permitted" and head.version < 256
        ),
        can_upload=bool(
            not owner_view
            and eligible
            and visit.starts_at <= timestamp
            and len(rows) < MAX_RETAINED
            and sum(row.state == "quarantined" for row in rows) < MAX_SELECTED
        ),
        synthetic_mode=mode,
        items=items,
    )
    return response, head, last, appointment, owner, duty, policy, rows


def require_upload(view):
    if not view.synthetic_mode:
        raise HTTPException(
            503, "Visit-photo collection is disabled; only generated test images are available."
        )
    if (
        view.effective_state != "permitted"
        or view.starts_at is None
        or view.deadline is None
        or not view.starts_at <= now() < view.deadline
    ):
        raise HTTPException(
            409,
            (
                "A current agreed visit, separate owner photo permission and active visit "
                "window are required."
            ),
        )


async def recovery_findings(database):
    failures = 0
    for head in (await database.scalars(select(VisitPhotoConsent))).all():
        try:
            await history(database, head)
        except HTTPException:
            failures += 1
    for row in (await database.scalars(select(VisitPhoto))).all():
        try:
            await photo_history(database, row)
            head = await database.get(VisitPhotoConsent, row.property_id)
            latest = await history(database, head)
            if row.state == "quarantined" and (
                latest.action != "permitted" or row.consent_version != latest.version
            ):
                failures += 1
        except HTTPException:
            failures += 1
    return failures
