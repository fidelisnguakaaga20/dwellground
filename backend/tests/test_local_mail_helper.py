import asyncio
import importlib.util
import json
from argparse import Namespace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

TOKEN = "S" * 43
ORIGIN = "http://127.0.0.1:3000"


def helper():
    spec = importlib.util.spec_from_file_location(
        "local_mail_helper", Path(__file__).resolve().parents[2] / "scripts/open_test_mail.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def message(directory, name="message.json", **overrides):
    directory.mkdir(parents=True, exist_ok=True)
    value = {
        "recipient": "founder@example.com",
        "purpose": "verify_email",
        "created_at": datetime.now(UTC).isoformat(),
        "link": f"{ORIGIN}/verify-email#token={TOKEN}",
    }
    value.update(overrides)
    (directory / name).write_text(json.dumps(value), encoding="utf-8")
    return value["link"]


def test_latest_matching_email_and_purpose_are_selected(tmp_path):
    module = helper()
    message(tmp_path, created_at=(datetime.now(UTC) - timedelta(minutes=1)).isoformat())
    expected = message(tmp_path, "new.json", link=f"{ORIGIN}/verify-email#token={'N' * 43}")
    message(tmp_path, "other.json", recipient="someone@example.com")
    message(
        tmp_path,
        "reset.json",
        purpose="reset_password",
        link=f"{ORIGIN}/reset-password#token={TOKEN}",
    )
    assert module.latest_link(tmp_path, "founder@example.com", "verify_email", ORIGIN) == expected


@pytest.mark.parametrize(
    "link",
    [
        f"https://evil.invalid/verify-email#token={TOKEN}",
        f"http://127.0.0.1:8000/verify-email#token={TOKEN}",
        f"{ORIGIN}/verify-email?token={TOKEN}",
        f"{ORIGIN}/reset-password#token={TOKEN}",
        f"{ORIGIN}/verify-email#token={TOKEN}&token={TOKEN}",
        f"{ORIGIN}/verify-email#token=short",
        f"http://name@127.0.0.1:3000/verify-email#token={TOKEN}",
    ],
)
def test_unexpected_destinations_or_tokens_are_never_opened(link):
    with pytest.raises(ValueError):
        helper().valid_link(link, ORIGIN, "verify_email")


@pytest.mark.parametrize("purpose, age", [("verify_email", 1441), ("reset_password", 16)])
def test_expired_messages_are_not_returned(purpose, age, tmp_path):
    message(
        tmp_path,
        purpose=purpose,
        created_at=(datetime.now(UTC) - timedelta(minutes=age)).isoformat(),
    )
    with pytest.raises(ValueError):
        helper().latest_link(tmp_path, "founder@example.com", purpose, ORIGIN)


def test_real_email_is_rejected_before_reading_configuration_or_database(monkeypatch):
    module = helper()

    def forbidden():
        raise AssertionError("Read configuration for a real recipient")

    monkeypatch.setattr(module, "Settings", forbidden)
    with pytest.raises(ValueError):
        asyncio.run(module.open_mail(Namespace(email="synthetic-name@gmail.com", purpose="verify")))


def test_empty_and_excessive_mailbox_files_fail_safely(tmp_path):
    module = helper()
    with pytest.raises(ValueError):
        module.latest_link(tmp_path, "founder@example.com", "verify_email", ORIGIN)
    (tmp_path / "large.json").write_bytes(b"x" * 16385)
    with pytest.raises(ValueError):
        module.latest_link(tmp_path, "founder@example.com", "verify_email", ORIGIN)


async def test_local_link_opens_only_after_database_guard_and_is_never_printed(
    tmp_path, monkeypatch, capsys
):
    module = helper()
    link = message(tmp_path / ".local/mail")
    called = []

    async def guarded(settings, engine):
        called.append("guard")

    async def dispose():
        called.append("dispose")

    settings = SimpleNamespace(
        database_url=SecretStr(
            "postgresql+asyncpg://synthetic:unused@127.0.0.1:15432/dwellground_dev"
        ),
        local_mailbox=".local/mail",
        auth_link_origin=ORIGIN,
    )
    monkeypatch.setattr(module, "WORKSPACE", tmp_path)
    monkeypatch.setattr(module, "Settings", lambda: settings)
    monkeypatch.setattr(
        module, "create_async_engine", lambda *a, **k: SimpleNamespace(dispose=dispose)
    )
    monkeypatch.setattr(module, "assert_owned_staff_database", guarded)

    def opened(value, new):
        assert called == ["guard", "dispose"] and value == link and new == 2
        return True

    monkeypatch.setattr(module.webbrowser, "open", opened)
    await module.open_mail(Namespace(email="founder@example.com", purpose="verify"))
    output = capsys.readouterr().out
    assert (
        "Opened the local test message" in output and TOKEN not in output and "unused" not in output
    )
