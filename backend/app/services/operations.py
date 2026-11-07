"""Operations status for monitoring and failed-job alerts (F30 first delivery, decision 157).

Counts only: never identifiers, names, addresses, file paths or message text, so the result
can go to a monitoring service or an alert email without carrying personal data. Reading
changes nothing.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import and_, func, select

from app.models.evidence_render import EvidenceRenderJob
from app.models.evidence_scan import EvidenceScanJob
from app.models.media import MediaJob
from app.models.notice import NoticeDelivery
from app.models.visit_photo_render import VisitPhotoRenderJob
from app.models.visit_photo_scan import VisitPhotoScanJob
from app.services import retention

# A worker reclaims an expired lease on its next pass; one still expired after this
# grace means no worker is running for that queue.
STUCK_GRACE = timedelta(minutes=15)
# Work still waiting this long after it became available means the queue is not moving.
OVERDUE = timedelta(minutes=30)
# Failures in this window raise an alert; older ones stay in the totals.
RECENT_FAILURES = timedelta(hours=24)
# The retention job runs daily; anything already due two days ago means it has stopped.
RETENTION_SLACK = timedelta(days=2)
# SRS section 40: recovery point at most 24 hours under the initial backup arrangement.
BACKUP_RECOVERY_POINT = timedelta(hours=24)
SNAPSHOT_NAME = re.compile(r"^(\d{8}T\d{6}Z)-[a-f0-9]{8}$")
# Encrypted off-device copies made by scripts/offsite_backup.py (decision 159).
OFFSITE_NAME = re.compile(r"^(\d{8}T\d{6}Z)-[a-f0-9]{8}\.dgbk$")


@dataclass(frozen=True)
class Queue:
    name: str
    model: type
    state: str
    available: str
    lease: str
    waiting: tuple[str, ...]
    running: str
    failed: tuple[str, ...]
    blocked: tuple[str, ...]


QUEUES = (
    Queue(
        "photo processing",
        MediaJob,
        "status",
        "available_at",
        "lease_until",
        ("pending", "retry"),
        "running",
        ("failed",),
        ("blocked",),
    ),
    Queue(
        "document scanning",
        EvidenceScanJob,
        "status",
        "available_at",
        "lease_until",
        ("pending", "retry"),
        "running",
        ("failed",),
        ("blocked",),
    ),
    Queue(
        "document pages",
        EvidenceRenderJob,
        "status",
        "available_at",
        "lease_until",
        ("pending", "retry"),
        "running",
        ("failed",),
        (),
    ),
    Queue(
        "visit photo scanning",
        VisitPhotoScanJob,
        "status",
        "available_at",
        "lease_until",
        ("pending", "retry"),
        "running",
        ("failed",),
        ("blocked",),
    ),
    Queue(
        "visit photo pages",
        VisitPhotoRenderJob,
        "status",
        "available_at",
        "lease_until",
        ("pending", "retry"),
        "running",
        ("failed",),
        (),
    ),
    Queue(
        "notice delivery",
        NoticeDelivery,
        "state",
        "next_attempt_at",
        "lease_expires_at",
        ("pending",),
        "sending",
        ("failed",),
        (),
    ),
)


async def queue_status(database, queue: Queue, moment: datetime) -> dict[str, int]:
    model = queue.model
    state = getattr(model, queue.state)
    available = getattr(model, queue.available)
    lease = getattr(model, queue.lease)
    failed = state.in_(queue.failed)

    def counted(condition):
        return func.count().filter(condition)

    row = (
        await database.execute(
            select(
                counted(state.in_(queue.waiting)),
                counted(and_(state.in_(queue.waiting), available < moment - OVERDUE)),
                counted(and_(state == queue.running, lease < moment - STUCK_GRACE)),
                counted(failed),
                counted(and_(failed, model.updated_at >= moment - RECENT_FAILURES)),
                counted(state.in_(queue.blocked)) if queue.blocked else func.count().filter(False),
            ).select_from(model)
        )
    ).one()
    keys = ("waiting", "overdue", "stuck", "failed", "failed_recently", "blocked")
    return dict(zip(keys, (int(value) for value in row), strict=True))


def latest_backup(root: Path, moment: datetime, *, offsite: bool = False) -> float | None:
    """Hours since the newest sealed local snapshot, or None when there is none.

    With ``offsite``, the newest complete encrypted copy in a destination folder instead;
    partial uploads are hidden dot files and never count.
    """
    newest = None
    if root.is_dir():
        for entry in root.iterdir():
            match = (OFFSITE_NAME if offsite else SNAPSHOT_NAME).match(entry.name)
            if not match:
                continue
            if offsite:
                if not entry.is_file() or entry.is_symlink() or entry.stat().st_size == 0:
                    continue
            elif not entry.is_dir() or not (entry / "snapshot.json").is_file():
                continue
            taken = datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
            newest = taken if newest is None or taken > newest else newest
    if newest is None:
        return None
    return round(max((moment - newest).total_seconds(), 0) / 3600, 1)


async def status(
    database,
    backups: Path | None,
    moment: datetime | None = None,
    offsite: Path | None = None,
) -> dict:
    moment = moment or retention.utc_now()
    queues = {queue.name: await queue_status(database, queue, moment) for queue in QUEUES}
    retention_late = sum((await retention.due(database, moment - RETENTION_SLACK)).values())
    attention = []
    for name, counts in queues.items():
        if counts["stuck"]:
            attention.append(f"{name}: {counts['stuck']} stuck after their lease ended")
        if counts["overdue"]:
            attention.append(f"{name}: {counts['overdue']} waiting more than 30 minutes")
        if counts["failed_recently"]:
            attention.append(f"{name}: {counts['failed_recently']} failed in the last 24 hours")
        if counts["blocked"]:
            attention.append(f"{name}: {counts['blocked']} blocked")
    if retention_late:
        attention.append(f"retention: {retention_late} items were already due two days ago")
    backup_age = latest_backup(backups, moment) if backups is not None else None
    if backups is not None:
        if backup_age is None:
            attention.append("backup: no sealed snapshot found")
        elif backup_age > BACKUP_RECOVERY_POINT.total_seconds() / 3600:
            attention.append(f"backup: newest snapshot is {backup_age} hours old (limit 24)")
    offsite_age = latest_backup(offsite, moment, offsite=True) if offsite is not None else None
    if offsite is not None:
        if offsite_age is None:
            attention.append("off-device backup: no encrypted copy found")
        elif offsite_age > BACKUP_RECOVERY_POINT.total_seconds() / 3600:
            attention.append(
                f"off-device backup: newest copy is {offsite_age} hours old (limit 24)"
            )
    return {
        "checked_at": moment.astimezone(UTC).isoformat(timespec="seconds"),
        "queues": queues,
        "retention_overdue": retention_late,
        "backup_age_hours": backup_age,
        "offsite_age_hours": offsite_age,
        "attention": attention,
    }
