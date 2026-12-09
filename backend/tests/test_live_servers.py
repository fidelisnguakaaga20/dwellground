"""F30: starting the live-test servers on this machine only (decision 168)."""

import importlib.util
import json
import os
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.core.config import SETTINGS_FILE_VARIABLE, Settings
from app.services.local_staff import (
    assert_live_test_service_database,
    assert_owned_service_database,
)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/live_servers.py"
OWNER = "postgresql+asyncpg://dwellground:unused-b@127.0.0.1:15432/dwellground_live_test"
APP = "postgresql+asyncpg://dwellground_live_app:unused-a@127.0.0.1:15432/dwellground_live_test"


def servers():
    spec = importlib.util.spec_from_file_location("live_servers_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_servers_never_get_the_schema_owner_address():
    content = (
        "# live test\n"
        f"DWELLGROUND_DATABASE_URL={APP}\n"
        f"DWELLGROUND_MIGRATION_DATABASE_URL={OWNER}\n"
        "DWELLGROUND_API_DOCS=false\n"
    )
    runtime = servers().runtime_settings(content)
    assert "unused-b" not in runtime and "MIGRATION" not in runtime
    assert f"DWELLGROUND_DATABASE_URL={APP}" in runtime
    assert "DWELLGROUND_API_DOCS=false" in runtime


def test_servers_get_no_other_dwellground_values(tmp_path):
    base = {
        "PATH": "x",
        "DWELLGROUND_DATABASE_URL": "development",
        "dwellground_media_scanner": "synthetic",
    }
    environment = servers().child_environment(base, tmp_path / "runtime.env")
    assert environment["PATH"] == "x"
    assert environment[SETTINGS_FILE_VARIABLE] == str(tmp_path / "runtime.env")
    assert environment["BACKEND_ORIGIN"] == "http://127.0.0.1:8100"
    leftover = {key for key in environment if key.upper().startswith("DWELLGROUND_")}
    assert leftover == {SETTINGS_FILE_VARIABLE}


def test_settings_read_only_the_chosen_file(monkeypatch, tmp_path):
    chosen = tmp_path / "chosen.env"
    chosen.write_text("DWELLGROUND_API_DOCS=false\n", encoding="utf-8")
    for key in [key for key in os.environ if key.upper().startswith("DWELLGROUND_")]:
        monkeypatch.delenv(key)
    monkeypatch.setenv(SETTINGS_FILE_VARIABLE, str(chosen))
    settings = Settings()
    assert settings.api_docs is False
    # backend/.env is not read at all, so no development database falls through.
    assert settings.database_url is None
    for bad in ("relative.env", str(tmp_path / "missing.env")):
        monkeypatch.setenv(SETTINGS_FILE_VARIABLE, bad)
        with pytest.raises(RuntimeError, match="existing settings file"):
            Settings()


def test_built_web_app_must_send_api_requests_to_the_live_api(tmp_path):
    module = servers()
    manifest = tmp_path / "routes-manifest.json"
    for rewrites in (
        [{"source": "/api/v1/:path*", "destination": "http://127.0.0.1:8100/api/v1/:path*"}],
        {
            "beforeFiles": [],
            "afterFiles": [
                {
                    "source": "/api/v1/:path*",
                    "destination": "http://127.0.0.1:8100/api/v1/:path*",
                }
            ],
            "fallback": [],
        },
    ):
        manifest.write_text(json.dumps({"rewrites": rewrites}), encoding="utf-8")
        module.check_built_web(manifest)
    manifest.write_text(
        json.dumps(
            {
                "rewrites": [
                    {
                        "source": "/api/v1/:path*",
                        "destination": "http://10.0.0.5:8000/api/v1/:path*",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="rebuild"):
        module.check_built_web(manifest)
    with pytest.raises(RuntimeError, match="Build the web app"):
        module.check_built_web(tmp_path / "missing.json")


def test_start_refuses_before_writing_anything(monkeypatch):
    module = servers()
    written = []
    monkeypatch.setattr(module, "running", lambda state: {})
    with pytest.raises(RuntimeError, match="would not start: run setup first"):
        module.start(lambda *a: written.append(a), lambda: "", lambda: ["run setup first"])
    monkeypatch.setattr(module, "port_in_use", lambda port: True)
    with pytest.raises(RuntimeError, match="must be free"):
        module.start(lambda *a: written.append(a), lambda: "", lambda: [])
    monkeypatch.setattr(module, "running", lambda state: {"api": 1})
    with pytest.raises(RuntimeError, match="already running"):
        module.start(lambda *a: written.append(a), lambda: "", lambda: [])
    assert written == []


def test_stop_ends_only_processes_this_tool_started(monkeypatch, tmp_path):
    module = servers()
    # This test process is not a live-test server, so it is never chosen.
    assert module.ours(os.getpid(), "api") is False
    assert module.ours(4_000_000_000, "web") is False
    state = tmp_path / "servers.json"
    state.write_text(json.dumps({"processes": {"api": os.getpid()}}), encoding="utf-8")
    ended = []
    monkeypatch.setattr(module, "STATE", state)
    monkeypatch.setattr(module, "end", ended.append)
    assert module.stop() == []
    assert ended == [] and not state.exists()
    assert module.stop() == []


async def test_live_test_workers_refuse_any_other_database():
    for environment, url in (
        ("live_test", OWNER),
        ("live_test", APP.replace("dwellground_live_test", "dwellground_dev")),
        ("live_test", None),
        ("development", APP),
    ):
        settings = Settings.model_construct(
            environment=environment, database_url=SecretStr(url) if url else None
        )
        with pytest.raises(RuntimeError, match="live-test workers run only"):
            await assert_live_test_service_database(settings, None)
    development = Settings.model_construct(environment="test", database_url=SecretStr(APP))
    with pytest.raises(RuntimeError, match="development database"):
        await assert_owned_service_database(development, None)


def test_servers_outlast_the_idle_connections_of_whoever_calls_them():
    """Decisions 164 and 221: each server keeps idle connections longer than its client."""
    plan = servers().commands()
    web, _ = plan["web"]
    assert web[web.index("--keepAliveTimeout") + 1] == "120000"  # cloudflared keeps 90 s
    api, _ = plan["api"]
    assert int(api[api.index("--timeout-keep-alive") + 1]) > 5  # the web proxy keeps 5 s
