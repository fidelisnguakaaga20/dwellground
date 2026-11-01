"""Synthetic visit-photo consent and quarantine; no original/preview access."""

import uuid

from anyio import WouldBlock, fail_after, to_thread
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select, text
from starlette.requests import ClientDisconnect

from app.models.visit_photo import VisitPhoto
from app.schemas.visit_photo import CollectionDetail, ConsentDecision, PhotoDetail, PhotoRemove
from app.services import evidence
from app.services import visit_photo as photos
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission

router = APIRouter(tags=["private synthetic visit-photo quarantine"])
STAFF = "/auth/visit-photos/{property_id}"
OWNER = "/landlord/properties/{property_id}/visit-photo-consent"
PERMISSION = "visit_photos:submit"


async def read(request, property_id, owner_view):
    async with session_factory(request)() as db, db.begin():
        actor = require_permission(
            await lookup_session(request, db), "properties:own" if owner_view else PERMISSION
        )
        return (await photos.load(db, actor, property_id, request.app.state.settings, owner_view))[
            0
        ]


@router.get(STAFF, response_model=CollectionDetail)
async def staff_read(property_id: uuid.UUID, request: Request):
    return await read(request, property_id, False)


@router.get(OWNER, response_model=CollectionDetail)
async def owner_read(property_id: uuid.UUID, request: Request):
    return await read(request, property_id, True)


@router.post(OWNER, response_model=CollectionDetail)
async def consent(property_id: uuid.UUID, payload: ConsentDecision, request: Request):
    factory, settings = session_factory(request), request.app.state.settings
    async with factory() as db, db.begin():
        actor_id = require_permission(await require_csrf(request, db), "properties:own").user.id
    if payload.action != "withdrawn":
        await enforce_limits(
            factory, [("visit-photo-consent", str(actor_id), settings.property_write_limit, 900)]
        )
    async with factory() as db:
        async with db.begin():
            actor = require_permission(await require_csrf(request, db), "properties:own")
            view, head, previous, appointment, owner, duty, policy, _ = await photos.load(
                db, actor, property_id, settings, True
            )
            if (
                payload.expected_version,
                payload.expected_visit_version,
                payload.expected_policy_version,
            ) != (view.version, view.visit_version, view.policy_version):
                raise HTTPException(
                    409, "The appointment, photo permission or policy changed. Reload first."
                )
            if payload.action == "permitted":
                if not view.synthetic_mode:
                    raise HTTPException(503, "Real visit-photo collection is disabled.")
                if not view.can_permit or not payload.acknowledgement:
                    raise HTTPException(
                        409,
                        "A current agreed appointment and explicit separate photo "
                        "permission are required.",
                    )
                values = dict(
                    visit_version=view.visit_version,
                    policy_version=policy.version,
                    policy_digest=policy.digest,
                    owner_id=owner.id,
                    verifier_id=duty.assignee_user_id,
                )
            else:
                if not view.can_withdraw:
                    raise HTTPException(409, "There is no active photo permission to withdraw.")
                values = {
                    key: getattr(previous, key)
                    for key in (
                        "visit_version",
                        "policy_version",
                        "policy_digest",
                        "owner_id",
                        "verifier_id",
                    )
                }
            await photos.withdraw_photos(db, property_id, actor.user.id)
            await photos.append_consent(
                db, property_id, head, actor.user.id, payload.action, values
            )
            response = (await photos.load(db, actor, property_id, settings, True))[0]
            if payload.action == "permitted" and response.effective_state != "permitted":
                raise HTTPException(409, "The photo permission deadline changed during saving.")
        if payload.action == "permitted" and photos.now() >= response.deadline:
            raise HTTPException(
                409, "Permission may have been recorded but its deadline passed. Reload first."
            )
        return response


@router.post(
    STAFF + "/{consent_version}/{request_id}/upload",
    response_model=PhotoDetail,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def upload(
    property_id: uuid.UUID, consent_version: int, request_id: uuid.UUID, request: Request
):
    factory, settings = session_factory(request), request.app.state.settings
    async with factory() as db, db.begin():
        actor = require_permission(await require_csrf(request, db), PERMISSION)
        view = (await photos.load(db, actor, property_id, settings, False))[0]
        photos.require_upload(view)
        if (
            consent_version != view.version
            or request.headers.get("x-visit-photo-attestation") != "confirmed"
        ):
            raise HTTPException(
                409, "Reload the exact photo permission and explicitly attest this test submission."
            )
        before, actor_id = (view.version, view.visit_version, view.policy_version), actor.user.id
    await enforce_limits(
        factory,
        [("visit-photo-upload", str(actor_id), settings.evidence_upload_account_limit, 900)],
    )
    limiter = request.app.state.evidence_intake_limiter
    try:
        limiter.acquire_nowait()
    except WouldBlock:
        raise HTTPException(429, "Private intake is busy. Try again later.") from None
    path, committed, attempted = None, False, False
    try:
        content = bytearray()
        try:
            with fail_after(30):
                async for chunk in request.stream():
                    if len(content) + len(chunk) > evidence.MAX_BYTES:
                        raise HTTPException(413, "Choose an image of at most 10 MiB.")
                    content.extend(chunk)
        except ClientDisconnect:
            raise HTTPException(400, "The image upload was interrupted.") from None
        except TimeoutError:
            raise HTTPException(408, "The image upload timed out.") from None
        try:
            metadata = await evidence.inspect_document(bytes(content))
        except TimeoutError:
            raise HTTPException(422, "Image validation exceeded its time limit.") from None
        if metadata.pop("pages") is not None or metadata["document_format"] == "PDF":
            raise HTTPException(422, "Visit photographs must be JPEG, PNG or WebP images.")
        async with factory() as db, db.begin():
            actor = require_permission(await require_csrf(request, db), PERMISSION)
            view, _, permission, appointment, owner, _, policy, rows = await photos.load(
                db, actor, property_id, settings, False
            )
            photos.require_upload(view)
            if before != (view.version, view.visit_version, view.policy_version):
                raise HTTPException(409, "The visit-photo permission changed during intake.")
            row = await db.scalar(
                select(VisitPhoto).where(
                    VisitPhoto.property_id == property_id, VisitPhoto.request_id == request_id
                )
            )
            source_digest = photos.digest([permission.digest, appointment.digest, policy.digest])
            if row:
                if (row.content_digest, row.source_digest, row.consent_version) != (
                    metadata["content_digest"],
                    source_digest,
                    consent_version,
                ):
                    raise HTTPException(
                        409, "This request key already belongs to another image or permission."
                    )
                return next(item for item in view.items if item.id == row.id)
            if (
                len(rows) >= photos.MAX_RETAINED
                or sum(r.state == "quarantined" for r in rows) >= photos.MAX_SELECTED
                or await evidence.retained_bytes(db, owner.id) + len(content)
                > settings.evidence_retained_bytes_limit
            ):
                raise HTTPException(409, "The retained private evidence limit has been reached.")
            await db.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": evidence.STORAGE_LOCK}
            )
            row = VisitPhoto(
                id=uuid.uuid4(),
                property_id=property_id,
                request_id=request_id,
                consent_version=consent_version,
                source_digest=source_digest,
                created_at=photos.now(),
                state="quarantined",
                version=1,
                **metadata,
            )
            db.add(row)
            await db.flush()
            path = await to_thread.run_sync(
                evidence.store_original, settings, row.id, bytes(content)
            )
            await photos.append_photo(db, row, actor.user.id, "uploaded")
            refreshed = (await photos.load(db, actor, property_id, settings, False))[0]
            result = next(item for item in refreshed.items if item.id == row.id)
            if not result.source_current or photos.now() >= refreshed.deadline:
                raise HTTPException(409, "The appointment or permission expired during intake.")
            attempted = True
        committed = True
        if photos.now() >= refreshed.deadline:
            raise HTTPException(
                409, "The upload may have been recorded but its deadline passed. Reload first."
            )
        return result
    finally:
        limiter.release()
        if path is not None and not committed and not attempted:
            await to_thread.run_sync(path.unlink, True)


@router.post(STAFF + "/{photo_id}/remove", response_model=CollectionDetail)
async def remove(
    property_id: uuid.UUID, photo_id: uuid.UUID, payload: PhotoRemove, request: Request
):
    factory, settings = session_factory(request), request.app.state.settings
    async with factory() as db, db.begin():
        actor = require_permission(await require_csrf(request, db), PERMISSION)
        _, _, _, _, _, _, _, rows = await photos.load(db, actor, property_id, settings, False)
        row = next((row for row in rows if row.id == photo_id), None)
        if row is None:
            raise HTTPException(404, "Visit-photo record not found.")
        _, permission = await photos.photo_history(db, row)
        if (
            permission.verifier_id != actor.user.id
            or row.state != "quarantined"
            or row.version != payload.expected_version
        ):
            raise HTTPException(409, "This visit photograph has already changed.")
        await photos.end_photo(db, row, actor.user.id, "removed")
        return (await photos.load(db, actor, property_id, settings, False))[0]
