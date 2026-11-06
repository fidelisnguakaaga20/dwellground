"""Bounded image inspection and non-web-accessible local quarantine, not scanning."""

import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIRECTORY, Settings
from app.models.auth import User
from app.models.photo import PhotoEvent, PropertyPhoto
from app.services import image_check
from app.services.image_check import MAX_PHOTO_BYTES, MAX_PHOTO_PIXELS  # noqa: F401

MAX_CURRENT_PHOTOS = 12
MAX_LIFETIME_PHOTOS = 24


def inspect_image(content: bytes) -> dict:
    try:
        return image_check.inspect_image(content)
    except image_check.ImageRejected as rejection:
        raise HTTPException(rejection.status, rejection.message) from None


def quarantine_directory(settings: Settings) -> Path:
    root = BACKEND_DIRECTORY.parent.resolve()
    directory = (root / settings.local_photo_quarantine).resolve()
    if not any(
        directory.is_relative_to(root / folder) and directory != root / folder
        for folder in (".cache", ".local")
    ):
        raise OSError("Quarantine must remain in an ignored workspace subdirectory.")
    return directory


def store_original(settings: Settings, photo_id: uuid.UUID, content: bytes) -> Path:
    directory = quarantine_directory(settings)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{photo_id.hex}.quarantine"
    # Exclusive creation: never follow/overwrite an existing file or a supplied filename.
    with path.open("xb") as target:
        try:
            target.write(content)
            target.flush()
            os.fsync(target.fileno())
        except BaseException:
            target.close()
            path.unlink(missing_ok=True)
            raise
    return path


def record_event(database: AsyncSession, photo: PropertyPhoto, user: User, action: str):
    database.add(
        PhotoEvent(photo_id=photo.id, actor_user_id=user.id, action=action, version=photo.version)
    )


async def withdraw_property_photos(database: AsyncSession, property_id: uuid.UUID, user: User):
    photos = (
        await database.scalars(
            select(PropertyPhoto)
            .where(PropertyPhoto.property_id == property_id, PropertyPhoto.state == "quarantined")
            .order_by(PropertyPhoto.id)
            .with_for_update()
        )
    ).all()
    for photo in photos:
        from app.services.media import cancel_photo_job

        await cancel_photo_job(database, photo.id)
        photo.state = "withdrawn"
        photo.version += 1
        photo.withdrawn_at = datetime.now(UTC)
        record_event(database, photo, user, "withdrawn")
