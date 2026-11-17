"""F31 fifth delivery: the founder rehearsal launcher's own logic (decision 178)."""

import importlib.util
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def load(name):
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rehearsal = load("rehearsal")

STATE = {
    "tenant_password": "made-up shared password",
    "tenants": [f"load-tenant-{number}@example.com" for number in range(7)],
    "listings": [f"listing-{number}" for number in range(10)],
}
STAFF = {
    key: {
        "email": f"rehearsal-{key}-abc123@example.com",
        "password": f"password-{key}",
        "role": role,
        "token": f"token-{key}",
    }
    for key, role in rehearsal.ROLES
}


def test_logins_name_every_role_and_the_seeded_owners():
    text = rehearsal.logins_text(STATE, STAFF)
    for key, role in rehearsal.ROLES:
        assert f"{role}:" in text and STAFF[key]["token"] in text
    # Ten listings at four per owner: owners 0, 4 and 8, in number order.
    assert "load-owner-0@example.com, load-owner-4@example.com, load-owner-8@example.com" in text
    assert "(and 3 in all)" in text and "(and 7 in all)" in text
    assert "load-tenant-5@example.com" not in text
    assert "made-up shared password" in text and "127.0.0.1:3000/staff-setup" in text


def test_staff_roles_are_the_four_m1_roles():
    assert {role for _, role in rehearsal.ROLES} == {
        "privileged_administrator",
        "administrator",
        "property_verifier",
        "field_reporter",
    }


def test_private_files_are_replaced_whole(tmp_path):
    target = tmp_path / "nested" / "logins.txt"
    rehearsal.write_private(target, "first")
    rehearsal.write_private(target, "second")
    assert target.read_text(encoding="utf-8") == "second"
    assert not target.with_suffix(".tmp").exists()


def test_mail_lists_newest_first_and_never_prints_links(tmp_path, monkeypatch, capsys):
    (tmp_path / "sms").mkdir()
    messages = [
        (tmp_path / "a.json", "a@example.com", "verify_email", "2026-11-12T01:00:00", "x"),
        (tmp_path / "b.json", "a@example.com", "reset_password", "2026-11-12T02:00:00", "y"),
        (tmp_path / "c.json", "b@example.com", "verify_email", "2026-11-12T03:00:00", "z"),
    ]
    for path, recipient, purpose, created, token in messages:
        link = f"{rehearsal.ORIGIN}/verify-email#token={token}"
        path.write_text(
            json.dumps(
                {"recipient": recipient, "purpose": purpose, "created_at": created, "link": link}
            ),
            encoding="utf-8",
        )
    (tmp_path / "sms" / "d.json").write_text(
        json.dumps(
            {
                "recipient": "+2347000000001",
                "purpose": "verify_phone",
                "code": "123456",
                "created_at": "2026-11-12T04:00:00",
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "broken.json").write_text("{", encoding="utf-8")
    monkeypatch.setattr(rehearsal.load_test, "MEDIA", tmp_path)
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    rehearsal.mail("a@example.com", open_link=True)
    output = capsys.readouterr().out
    assert output.index("reset_password") < output.index("verify_email")
    assert "b@example.com" not in output and "#token=" not in output
    assert opened == [f"{rehearsal.ORIGIN}/verify-email#token=y"]
    rehearsal.mail("+2347000000001", open_link=False)
    assert "code 123456" in capsys.readouterr().out


def test_mail_refuses_real_looking_addresses_and_foreign_links(tmp_path, monkeypatch):
    import pytest

    monkeypatch.setattr(rehearsal.load_test, "MEDIA", tmp_path)
    with pytest.raises(SystemExit):
        rehearsal.mail("someone@gmail.com", open_link=False)
    (tmp_path / "e.json").write_text(
        json.dumps(
            {
                "recipient": "c@example.com",
                "purpose": "verify_email",
                "created_at": "2026-11-12T05:00:00",
                "link": "https://elsewhere.example/verify-email#token=q",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("webbrowser.open", lambda link: pytest.fail("must not open"))
    with pytest.raises(SystemExit):
        rehearsal.mail("c@example.com", open_link=True)


def test_stop_ends_only_recorded_processes_that_are_still_ours(tmp_path, monkeypatch, capsys):
    root = str(rehearsal.ROOT)
    lines = {
        1: "python scripts/rehearsal.py start",
        2: rf"node {root}\frontend\node_modules\next\dist\bin\next start --port 3000",
        3: rf"python {root}\scripts\media_worker.py --test-database",
        # Reused process numbers: a different program, and a web server elsewhere.
        4: "notepad.exe",
        5: r"node C:\elsewhere\node_modules\next\dist\bin\next start",
    }
    monkeypatch.setattr(rehearsal.live_servers, "command_line", lambda pid: lines.get(pid, ""))
    ended = []
    monkeypatch.setattr(rehearsal.live_servers, "end", ended.append)
    record = tmp_path / "processes.json"
    monkeypatch.setattr(rehearsal, "PROCESSES", record)
    record.write_text(json.dumps({"api": 1, "web": 2, "media": 3}), encoding="utf-8")
    rehearsal.stop_leftovers()
    assert ended == [1, 2, 3] and not record.exists()
    ended.clear()
    record.write_text(json.dumps({"api": 4, "web": 5, "media": 9}), encoding="utf-8")
    rehearsal.stop_leftovers()
    assert ended == [] and "Stopped 0" in capsys.readouterr().out
    rehearsal.stop_leftovers()
    assert "Nothing to stop." in capsys.readouterr().out


def test_failures_print_one_plain_line_and_no_secret(capsys):
    # Decision 184: a stopped database gives a short hint, never a raw driver trace.
    secret = "postgresql://owner:made-up-secret@127.0.0.1:15432/x"

    def refused():
        raise ConnectionRefusedError(1225, secret)

    def broken():
        raise RuntimeError(secret)

    assert rehearsal.load_test.short_failure(refused) == 1
    assert rehearsal.load_test.short_failure(broken) == 1
    assert rehearsal.load_test.short_failure(lambda: 0) == 0
    error = capsys.readouterr().err
    assert "dev_database.py start" in error
    assert "RuntimeError" in error
    assert "made-up-secret" not in error and "Traceback" not in error
