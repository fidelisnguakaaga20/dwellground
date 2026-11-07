"""F30 first delivery: operations status and failed-job alerts (decision 157)."""

import importlib.util
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import update

from app.models.media import MediaJob
from app.models.notice import NoticeDelivery
from app.services import operations
from tests.auth.support import post
from tests.auth.test_enquiry import tenant
from tests.auth.test_notice import notify
from tests.auth.test_photo import prepare as owner_draft
from tests.auth.test_photo import upload as upload_photo
from tests.auth.test_retention import age_property, factory

pytestmark = pytest.mark.integration
SCRIPT = Path(__file__).resolve().parents[3] / "scripts/ops_check.py"


async def status(auth_env, backups=None, moment=None):
    async with factory(auth_env)() as database:
        return await operations.status(database, backups, moment)


async def deliveries(auth_env, **values):
    async with auth_env.engine.begin() as db:
        await db.execute(update(NoticeDelivery).values(**values))


async def test_queues_count_waiting_overdue_stuck_blocked_and_failed_work(auth_env):
    async with auth_env.client() as renter, auth_env.client() as owner:
        await tenant(auth_env, renter)
        saved = await post(
            renter, "notice-settings", {"email": True, "sms": False, "expected_version": 0}
        )
        assert saved.status_code == 200
        await notify(auth_env, "tenant@example.com")
        _, draft = await owner_draft(auth_env, owner)
        assert (await upload_photo(owner, draft)).status_code == 200

        result = await status(auth_env)
        notices = result["queues"]["notice delivery"]
        assert notices["waiting"] == 1 and notices["overdue"] == 0
        assert result["queues"]["photo processing"]["waiting"] == 1
        assert result["attention"] == [] and result["backup_age_hours"] is None

        now = datetime.now(UTC)
        await deliveries(auth_env, next_attempt_at=now - timedelta(minutes=31))
        result = await status(auth_env)
        assert result["queues"]["notice delivery"]["overdue"] == 1
        assert result["attention"] == ["notice delivery: 1 waiting more than 30 minutes"]

        # A worker that took a lease and vanished leaves the work stuck.
        await deliveries(
            auth_env,
            state="sending",
            lease_token=uuid.uuid4(),
            lease_expires_at=now - timedelta(minutes=10),
        )
        assert (await status(auth_env))["queues"]["notice delivery"]["stuck"] == 0
        await deliveries(auth_env, lease_expires_at=now - timedelta(minutes=16))
        result = await status(auth_env)
        assert result["queues"]["notice delivery"]["stuck"] == 1
        assert result["attention"] == ["notice delivery: 1 stuck after their lease ended"]

        # Recent failures alert; old ones only stay in the totals.
        await deliveries(
            auth_env, state="failed", lease_token=None, lease_expires_at=None, updated_at=now
        )
        result = await status(auth_env)
        assert result["queues"]["notice delivery"]["failed_recently"] == 1
        assert result["attention"] == ["notice delivery: 1 failed in the last 24 hours"]
        await deliveries(auth_env, updated_at=now - timedelta(days=2))
        result = await status(auth_env)
        assert result["queues"]["notice delivery"]["failed"] == 1
        assert result["queues"]["notice delivery"]["failed_recently"] == 0
        assert result["attention"] == []

        async with auth_env.engine.begin() as db:
            await db.execute(update(MediaJob).values(status="blocked", error_code="scanner"))
        result = await status(auth_env)
        assert result["attention"] == ["photo processing: 1 blocked"]
        # Counts only: no identifiers, addresses, email addresses or labels.
        text = str(result)
        assert "tenant@example.com" not in text and draft not in text
        assert "Synthetic Flat A" not in text


async def test_retention_alert_only_when_work_was_due_two_days_ago(auth_env):
    async with auth_env.client() as owner:
        _, draft = await owner_draft(auth_env, owner)
        await age_property(auth_env, draft, 366)
        result = await status(auth_env)
        assert result["retention_overdue"] == 0 and result["attention"] == []
        await age_property(auth_env, draft, 368)
        result = await status(auth_env)
        assert result["retention_overdue"] == 1
        assert result["attention"] == ["retention: 1 items were already due two days ago"]


def snapshot(root, taken, sealed=True, name=None):
    directory = root / (name or f"{taken:%Y%m%dT%H%M%SZ}-{os.urandom(4).hex()}")
    directory.mkdir()
    if sealed:
        (directory / "snapshot.json").write_text("{}", encoding="utf-8")
    return directory


def test_backup_age_uses_only_sealed_snapshots(tmp_path):
    moment = datetime(2026, 11, 7, 12, 0, tzinfo=UTC)
    assert operations.latest_backup(tmp_path / "missing", moment) is None
    assert operations.latest_backup(tmp_path, moment) is None
    snapshot(tmp_path, moment - timedelta(hours=30))
    # An unsealed (interrupted) snapshot and unrelated folders never count.
    snapshot(tmp_path, moment - timedelta(hours=1), sealed=False)
    snapshot(tmp_path, moment, name="notes")
    assert operations.latest_backup(tmp_path, moment) == 30.0
    snapshot(tmp_path, moment - timedelta(hours=2))
    assert operations.latest_backup(tmp_path, moment) == 2.0


async def test_backup_recovery_point_raises_attention(auth_env, tmp_path):
    moment = datetime.now(UTC)
    result = await status(auth_env, tmp_path, moment)
    assert result["attention"] == ["backup: no sealed snapshot found"]
    snapshot(tmp_path, moment - timedelta(hours=25))
    result = await status(auth_env, tmp_path, moment)
    assert result["backup_age_hours"] == 25.0
    assert result["attention"] == ["backup: newest snapshot is 25.0 hours old (limit 24)"]
    snapshot(tmp_path, moment - timedelta(hours=3))
    assert (await status(auth_env, tmp_path, moment))["attention"] == []


def test_offsite_age_counts_only_complete_encrypted_copies(tmp_path):
    moment = datetime(2026, 11, 7, 12, 0, tzinfo=UTC)
    assert operations.latest_backup(tmp_path, moment, offsite=True) is None

    def copy(age, name=None, data=b"x"):
        stamp = (moment - age).strftime("%Y%m%dT%H%M%SZ")
        path = tmp_path / (name or f"{stamp}-0a1b2c3d.dgbk")
        path.write_bytes(data)

    copy(timedelta(hours=26))
    # Partial uploads, empty files, folders and plain snapshots never count.
    copy(timedelta(hours=1), name=".20261107T110000Z-0a1b2c3d.0123.partial")
    copy(timedelta(hours=1), name="20261107T110000Z-0a1b2c3e.dgbk", data=b"")
    (tmp_path / "20261107T113000Z-0a1b2c3f.dgbk").mkdir()
    (tmp_path / "20261107T113000Z-0a1b2c40").mkdir()
    assert operations.latest_backup(tmp_path, moment, offsite=True) == 26.0
    copy(timedelta(hours=4))
    assert operations.latest_backup(tmp_path, moment, offsite=True) == 4.0


async def test_offsite_recovery_point_raises_attention(auth_env, tmp_path):
    moment = datetime.now(UTC)
    offsite = tmp_path / "offsite"
    offsite.mkdir()

    async def check():
        async with factory(auth_env)() as database:
            return await operations.status(database, None, moment, offsite=offsite)

    assert (await check())["attention"] == ["off-device backup: no encrypted copy found"]
    stamp = (moment - timedelta(hours=30)).strftime("%Y%m%dT%H%M%SZ")
    (offsite / f"{stamp}-0a1b2c3d.dgbk").write_bytes(b"x")
    result = await check()
    assert result["offsite_age_hours"] == 30.0 and result["backup_age_hours"] is None
    assert result["attention"] == ["off-device backup: newest copy is 30.0 hours old (limit 24)"]


def test_api_check_accepts_only_plain_origins():
    spec = importlib.util.spec_from_file_location("ops_check", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    for bad in ("file:///etc/passwd", "ftp://example.test", "http://", "http://h?x=1"):
        with pytest.raises(ValueError):
            script.api_ready(bad)
    # Nothing listens on this reserved port, so the check reports not ready.
    assert script.api_ready("http://127.0.0.1:9") is False
