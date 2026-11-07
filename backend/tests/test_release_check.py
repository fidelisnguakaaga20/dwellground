"""F30 second delivery: the one-command release check's own logic (decision 158)."""

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def load(name):
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = load("release_check")
scan = load("secret_scan")


def test_groups_are_contiguous_sorted_and_cover_every_file():
    files = [f"tests/auth/test_{name}.py" for name in "kbjacfdihge"]
    groups = release.test_groups(files, size=4)
    assert [len(group) for group in groups] == [4, 4, 3]
    flattened = [path for group in groups for path in group]
    assert flattened == sorted(files) and len(set(flattened)) == len(files)
    assert release.test_groups([], size=4) == []


def test_every_backend_test_file_is_planned():
    files = release.backend_test_files()
    assert "tests/auth/test_operations.py" in files and "tests/test_release_check.py" in files
    assert all(path.startswith("tests/") and path.endswith(".py") for path in files)
    planned = [path for group in release.test_groups(files) for path in group]
    assert planned == sorted(files)


JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" errors="1" failures="1" skipped="1" tests="5">
<testcase classname="tests.auth.test_a" name="test_ok"/>
<testcase classname="tests.auth.test_a" name="test_also_ok"/>
<testcase classname="tests.auth.test_a" name="test_bad[photo case]">
<failure message="x"/></testcase>
<testcase classname="tests.auth.test_b" name="test_broken"><error message="y"/></testcase>
<testcase classname="tests.auth.test_b" name="test_db"><skipped message="no db"/></testcase>
</testsuite></testsuites>"""


def test_junit_summary_counts_skips_as_problems(tmp_path):
    report = tmp_path / "group.xml"
    report.write_text(JUNIT, encoding="utf-8")
    summary = release.junit_summary(report)
    assert summary["tests"] == 5 and summary["passed"] == 2
    assert (summary["failures"], summary["errors"], summary["skipped"]) == (1, 1, 1)
    assert summary["problems"] == [
        "failure: tests.auth.test_a::test_bad[photo case]",
        "error: tests.auth.test_b::test_broken",
        "skipped: tests.auth.test_b::test_db",
    ]


def test_redaction_removes_longer_secrets_first():
    secrets = sorted({"abc123", "abc123xyz789"}, key=len, reverse=True)
    line = "url postgresql://u:abc123xyz789@h/db and abc123"
    assert release.redact(line, secrets) == "url postgresql://u:[redacted]@h/db and [redacted]"


def test_resume_continues_only_the_same_commit(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(release, "RUNS", tmp_path)
    resume = SimpleNamespace(resume=True)
    first = release.open_run(SimpleNamespace(resume=False), "a" * 40, [])
    first.record("ruff", "passed", summary="clean")
    again = release.open_run(resume, "a" * 40, [])
    assert again.directory == first.directory and again.passed("ruff")
    # A different commit never inherits earlier passes.
    other = release.open_run(resume, "b" * 40, [])
    assert other.directory != first.directory and not other.passed("ruff")
    state = json.loads((other.directory / "state.json").read_text(encoding="utf-8"))
    assert state["commit"] == "b" * 40 and state["steps"] == {}
    assert "No earlier run for this commit" in capsys.readouterr().out


def test_secret_scan_includes_database_passwords_and_ignores_short_values():
    class Fake:
        model_fields = {"database_url": None, "phone_otp_key": None, "short": None, "plain": None}
        database_url = SecretStr("postgresql+asyncpg://user:longpassword1@127.0.0.1:15432/db")
        phone_otp_key = SecretStr("k" * 43)
        short = SecretStr("abc")
        plain = "not a secret field"

    names = [name for name, _ in scan.configured_secrets(Fake())]
    assert names == ["database_url", "database_url password", "phone_otp_key"]


@pytest.mark.parametrize("command", ["python -m pytest -q", "C:/x/pytest.exe", "browser_check.py"])
def test_overlapping_test_processes_are_recognised(monkeypatch, command):
    rows = [{"ProcessId": 1, "CommandLine": command}, {"ProcessId": 2, "CommandLine": "node x"}]

    def fake_run(*args, **kwargs):
        if release.os.name == "nt":
            return SimpleNamespace(stdout=json.dumps(rows))
        return SimpleNamespace(stdout=f"1 {command}\n2 node x\n")

    monkeypatch.setattr(release.subprocess, "run", fake_run)
    assert release.other_test_processes() == [command]
