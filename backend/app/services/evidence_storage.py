"""Shared private evidence quotas; callers serialize writers using STORAGE_LOCK."""

import os
import re
import stat

from fastapi import HTTPException

from app.core.config import BACKEND_DIRECTORY


def derivative_directory(settings):
    from app.services.evidence import quarantine_directory
    from app.services.media import derivative_directory as photo_derivatives
    from app.services.photo import quarantine_directory as photo_originals

    root = BACKEND_DIRECTORY.parent.resolve()
    path = (root / settings.local_evidence_derivatives).resolve()
    others = (
        quarantine_directory(settings),
        photo_derivatives(settings),
        photo_originals(settings),
    )
    if not any(
        path.is_relative_to(root / name) and path != root / name for name in (".local", ".cache")
    ) or any(path == p or path.is_relative_to(p) or p.is_relative_to(path) for p in others):
        raise OSError("Evidence derivatives require separate private workspace storage.")
    return path


def reserve(settings, byte_size, files=1):
    from app.services import evidence

    total, count = 0, 0
    for directory, suffix, limit in (
        (evidence.quarantine_directory(settings), "quarantine", evidence.MAX_BYTES),
        (derivative_directory(settings), "webp", 2 * 1024 * 1024),
    ):
        if not directory.exists():
            continue
        if directory.is_symlink():
            raise OSError("Private evidence storage cannot be a link.")
        for path in directory.iterdir():
            info = path.lstat()
            if (
                not stat.S_ISREG(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & 0x400
                or not re.fullmatch(r"[a-f0-9]{32}\." + suffix, path.name)
                or info.st_size > limit
            ):
                raise OSError("Unexpected private evidence storage entry.")
            count += 1
            total += info.st_size
    if count + files > evidence.MAX_STORAGE_FILES or total + byte_size > evidence.MAX_STORAGE_BYTES:
        raise HTTPException(409, "The local retained evidence storage limit has been reached.")


def store_pages(settings, pages, keys, created):
    reserve(settings, sum(len(p.content) for p in pages), len(pages))
    directory = derivative_directory(settings)
    directory.mkdir(parents=True, exist_ok=True)
    for page, key in zip(pages, keys, strict=True):
        path = directory / f"{key.hex}.webp"
        with path.open("xb") as target:
            created.append(path)
            target.write(page.content)
            target.flush()
            os.fsync(target.fileno())
