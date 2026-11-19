"""F30: the server's systemd units keep the live test running safely (decision 187)."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/server_units.py"
SERVICES = ("database", "api", "web", "media", "notices")


@pytest.fixture(scope="module")
def units():
    spec = importlib.util.spec_from_file_location("server_units_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.units("dwellground", Path("/usr/lib/postgresql/18/bin"))


def lines(unit, key):
    return [line.split("=", 1)[1] for line in unit.splitlines() if line.startswith(key + "=")]


def test_every_long_running_program_restarts_and_starts_at_boot(units):
    for name in SERVICES:
        unit = units[f"dwellground-{name}.service"]
        assert "Restart=always" in unit
        assert "WantedBy=multi-user.target" in unit
        assert lines(unit, "User") == ["dwellground"]


def test_programs_listen_on_loopback_only_and_trust_no_forwarded_headers(units):
    api = lines(units["dwellground-api.service"], "ExecStart")[0]
    web = lines(units["dwellground-web.service"], "ExecStart")[0]
    database = lines(units["dwellground-database.service"], "ExecStart")[0]
    assert "--host 127.0.0.1 --port 8100" in api and "--no-proxy-headers" in api
    assert "--hostname 127.0.0.1 --port 3000" in web
    assert "-h 127.0.0.1 -p 15432" in database
    assert "0.0.0.0" not in "".join(units.values())


def test_servers_get_only_the_runtime_settings_file(units):
    for name in ("api", "web", "media", "notices", "retention"):
        settings = [
            value
            for value in lines(units[f"dwellground-{name}.service"], "Environment")
            if value.strip("'").startswith("DWELLGROUND_")
        ]
        assert len(settings) == 1 and "runtime.env" in settings[0]
    everything = "".join(units.values())
    assert "postgresql" + "+asyncpg://" not in everything
    assert "live-test.env" not in everything and "MIGRATION" not in everything


def test_programs_run_unprivileged_with_read_only_code(units):
    for name, unit in units.items():
        if not name.endswith(".service"):
            continue
        assert "NoNewPrivileges=yes" in unit and "ProtectSystem=strict" in unit
        assert "CapabilityBoundingSet=\n" in unit
        writable = lines(unit, "ReadWritePaths")[0].split()
        assert all(Path(path).name in {".local", ".cache", "cache"} for path in writable)


def test_retention_runs_at_boot_and_daily_and_backups_nightly(units):
    assert "OnBootSec=10min" in units["dwellground-retention.timer"]
    assert "OnCalendar=*-*-* 04:15" in units["dwellground-retention.timer"]
    assert "OnCalendar=*-*-* 02:30" in units["dwellground-backup.timer"]
    backup = units["dwellground-backup.service"]
    start = lines(backup, "ExecStart")[0]
    assert "live_test.py" in start and start.endswith(" backup")
    assert "/usr/lib/postgresql/18/bin:" in backup
    assert "DWELLGROUND_SETTINGS_FILE" not in backup


def test_workers_check_themselves_before_starting(units):
    for name, script in (("media", "media_worker.py"), ("notices", "notification_worker.py")):
        pre = lines(units[f"dwellground-{name}.service"], "ExecStartPre")
        assert len(pre) == 1 and script in pre[0] and pre[0].endswith(" --check")
