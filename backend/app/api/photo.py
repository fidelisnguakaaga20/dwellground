"""Owner metadata and quarantine intake. No original/thumbnail download endpoint."""

import hashlib
import uuid
from datetime import UTC, datetime

from anyio import WouldBlock, fail_after, to_thread
from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import func, select
from starlette.requests import ClientDisconnect

from app.integrations.media_scanner import MediaFailure
from app.models.media import MediaJob
from app.models.photo import PropertyPhoto
from app.schemas.photo import PhotoDetail, PhotoList, PhotoRemove
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.media import (
    MAX_ATTEMPTS,
    MAX_DERIVATIVE_BYTES,
    cancel_photo_job,
    derivative_directory,
    photo_detail,
    retained_bytes,
)
from app.services.mfa import require_permission
from app.services.photo import (
    MAX_CURRENT_PHOTOS,
    MAX_LIFETIME_PHOTOS,
    MAX_PHOTO_BYTES,
    inspect_image,
    record_event,
    store_original,
)
from app.services.property import owned, write_limits

router = APIRouter(prefix="/landlord/properties", tags=["private photo quarantine"])


@router.get("/{property_id}/photos", response_model=PhotoList)
async def list_photos(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        await owned(database, context.user, property_id)
        photos = (
            await database.scalars(
                select(PropertyPhoto)
                .where(PropertyPhoto.property_id == property_id)
                .order_by(PropertyPhoto.created_at, PropertyPhoto.id)
            )
        ).all()
        jobs = {
            job.photo_id: job
            for job in (
                await database.scalars(
                    select(MediaJob).where(MediaJob.photo_id.in_([photo.id for photo in photos]))
                )
            ).all()
        }
        return PhotoList(
            items=[photo_detail(photo, jobs.get(photo.id)) for photo in photos],
            current_count=sum(photo.state == "quarantined" for photo in photos),
            scanner_configured=request.app.state.settings.media_scanner != "unconfigured",
        )


async def upload_identity(request: Request, property_id: uuid.UUID):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        if parent.state != "draft":
            raise HTTPException(409, "This property is archived. Photos cannot be changed.")
        return context.user.id


@router.post(
    "/{property_id}/photos/{request_id}/upload",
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
async def upload_photo(property_id: uuid.UUID, request_id: uuid.UUID, request: Request):
    user_id = await upload_identity(request, property_id)
    await enforce_limits(
        session_factory(request),
        [
            (
                "photo-upload",
                str(user_id),
                request.app.state.settings.photo_upload_account_limit,
                900,
            )
        ],
    )
    limiter = request.app.state.photo_intake_limiter
    try:
        limiter.acquire_nowait()
    except WouldBlock:
        raise HTTPException(429, "Photo intake is busy. Try again shortly.") from None
    created_path = None
    committed = False
    commit_attempted = False
    try:
        content = bytearray()
        try:
            with fail_after(30):
                async for chunk in request.stream():
                    if len(content) + len(chunk) > MAX_PHOTO_BYTES:
                        raise HTTPException(413, "Choose an image of at most 10 MiB.")
                    content.extend(chunk)
        except ClientDisconnect:
            raise HTTPException(400, "The photo upload was interrupted.") from None
        except TimeoutError:
            raise HTTPException(408, "The photo upload timed out. Try again.") from None
        metadata = await to_thread.run_sync(inspect_image, bytes(content))
        async with session_factory(request)() as database, database.begin():
            context = require_permission(await require_csrf(request, database), "properties:own")
            parent = await owned(database, context.user, property_id)
            if parent.state != "draft":
                raise HTTPException(409, "This property is archived. Photos cannot be changed.")
            existing = await database.scalar(
                select(PropertyPhoto).where(
                    PropertyPhoto.property_id == property_id, PropertyPhoto.request_id == request_id
                )
            )
            if existing is not None:
                if existing.content_digest != metadata["content_digest"]:
                    raise HTTPException(409, "This upload key was already used for another image.")
                return photo_detail(existing, await database.get(MediaJob, existing.id))
            current, lifetime = (
                await database.execute(
                    select(
                        func.count().filter(PropertyPhoto.state == "quarantined"), func.count()
                    ).where(PropertyPhoto.property_id == property_id)
                )
            ).one()
            retained = await retained_bytes(database, context.user.id)
            if current >= MAX_CURRENT_PHOTOS:
                raise HTTPException(409, "This property already has twelve current photos.")
            if (
                lifetime >= MAX_LIFETIME_PHOTOS
                or retained + len(content) > request.app.state.settings.photo_retained_bytes_limit
            ):
                raise HTTPException(
                    409, "The local prototype photo retention limit has been reached."
                )
            photo = PropertyPhoto(
                id=uuid.uuid4(), property_id=property_id, request_id=request_id, **metadata
            )
            database.add(photo)
            await database.flush()
            job = MediaJob(photo_id=photo.id)
            database.add(job)
            created_path = await to_thread.run_sync(
                store_original, request.app.state.settings, photo.id, bytes(content)
            )
            record_event(database, photo, context.user, "uploaded")
            await database.flush()
            result = photo_detail(photo, job)
            commit_attempted = True
        committed = True
        return result
    finally:
        limiter.release()
        if created_path is not None and not committed and not commit_attempted:
            # Only the exclusive UUID file created by this request can be removed here.
            await to_thread.run_sync(created_path.unlink, True)


@router.post("/{property_id}/photos/{photo_id}/remove", response_model=PhotoDetail)
async def remove_photo(
    property_id: uuid.UUID, photo_id: uuid.UUID, payload: PhotoRemove, request: Request
):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        if parent.state != "draft":
            raise HTTPException(409, "This property is archived. Photos cannot be changed.")
        photo = await database.scalar(
            select(PropertyPhoto)
            .where(PropertyPhoto.id == photo_id, PropertyPhoto.property_id == property_id)
            .with_for_update()
        )
        if photo is None:
            raise HTTPException(404, "Photo record not found.")
        if photo.version != payload.expected_version or photo.state != "quarantined":
            raise HTTPException(409, "This photo changed. Reload before continuing.")
        photo.state = "removed"
        photo.version += 1
        photo.withdrawn_at = datetime.now(UTC)
        record_event(database, photo, context.user, "removed")
        await cancel_photo_job(database, photo.id)
        await database.flush()
        return photo_detail(photo, await database.get(MediaJob, photo.id))


@router.post("/{property_id}/photos/{photo_id}/retry", response_model=PhotoDetail)
async def retry_photo(
    property_id: uuid.UUID, photo_id: uuid.UUID, payload: PhotoRemove, request: Request
):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        photo = await database.scalar(
            select(PropertyPhoto)
            .where(PropertyPhoto.id == photo_id, PropertyPhoto.property_id == property_id)
            .with_for_update()
        )
        if photo is None:
            raise HTTPException(404, "Photo record not found.")
        job = await database.scalar(
            select(MediaJob).where(MediaJob.photo_id == photo_id).with_for_update()
        )
        if (
            parent.state != "draft"
            or photo.state != "quarantined"
            or job is None
            or job.status not in {"blocked", "failed"}
            or job.version != payload.expected_version
            or job.attempts >= MAX_ATTEMPTS
        ):
            raise HTTPException(409, "This photo cannot be retried. Reload its processing status.")
        job.status, job.error_code = "pending", None
        job.available_at = job.updated_at = datetime.now(UTC)
        job.version += 1
        await database.flush()
        return photo_detail(photo, job)


@router.get(
    "/{property_id}/photos/{photo_id}/preview",
    response_class=Response,
    responses={
        200: {"content": {"image/webp": {"schema": {"type": "string", "format": "binary"}}}}
    },
)
async def private_preview(property_id: uuid.UUID, photo_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        photo = await database.scalar(
            select(PropertyPhoto).where(
                PropertyPhoto.id == photo_id, PropertyPhoto.property_id == property_id
            )
        )
        if photo is None:
            raise HTTPException(404, "Photo record not found.")
        job = await database.get(MediaJob, photo_id)
        if (
            parent.state != "draft"
            or photo.state != "quarantined"
            or job is None
            or job.status != "ready"
        ):
            raise HTTPException(404, "A private preview is not available.")
        try:
            path = (
                derivative_directory(request.app.state.settings) / f"{job.derivative_key.hex}.webp"
            )
        except MediaFailure:
            raise HTTPException(503, "The private preview is temporarily unavailable.") from None

        def read():
            if path.is_symlink() or not path.is_file():
                raise HTTPException(503, "The private preview is temporarily unavailable.")
            with path.open("rb") as source:
                content = source.read(MAX_DERIVATIVE_BYTES + 1)
            if (
                len(content) != job.derivative_bytes
                or hashlib.sha256(content).hexdigest() != job.derivative_digest
            ):
                raise HTTPException(503, "The private preview is temporarily unavailable.")
            return content

        content = await to_thread.run_sync(read)
        return Response(
            content,
            media_type="image/webp",
            headers={
                "Content-Disposition": 'inline; filename="private-photo.webp"',
                "Cross-Origin-Resource-Policy": "same-origin",
                "Referrer-Policy": "no-referrer",
            },
        )
