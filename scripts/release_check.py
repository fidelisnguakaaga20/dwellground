"""Run every DWELLGROUND release check with one command (F30 second delivery, decision 158).

Steps, in order: preflight (clean tree, no other test run, project database up, preview
ports free), Ruff, secret scan, frontend lint/types/build, the backend suite in
resumable groups, browser journeys, and count-only retention/operations reports.

Every run is tied to one commit. ``--resume`` continues the newest run for the same
commit and skips what already passed; a different commit or a changed tree starts over,
because a code change invalidates earlier passes. Logs are redacted of configured
secrets and kept under ``.cache/release/<run>/``. A skipped test counts as not passed.
Nothing is pushed, deployed or connected.

Exit 0 when every step passed, 1 when a step failed, 2 when the check could not start.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

WORKSPACE = Path(__file__).resolve().parents[1]
BACKEND = WORKSPACE / "backend"
FRONTEND = WORKSPACE / "frontend"
RUNS = WORKSPACE / ".cache/release"
PYTHON = sys.executable
STEPS = ("preflight", "ruff", "secrets", "frontend", "backend", "browser", "reports")
GROUP_SIZE = 8
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


class CheckError(RuntimeError):
    """The release check could not start or continue safely."""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def git(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments],
        cwd=WORKSPACE,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        check=True,
    ).stdout.strip()


def redactions() -> list[str]:
    sys.path.insert(0, str(WORKSPACE / "scripts"))
    sys.path.insert(0, str(BACKEND))
    from app.core.config import Settings
    from secret_scan import configured_secrets

    return sorted(
        {value for _, value in configured_secrets(Settings())}, key=len, reverse=True
    )


def redact(line: str, secrets: list[str]) -> str:
    for secret in secrets:
        line = line.replace(secret, "[redacted]")
    return line


def test_groups(files: list[str], size: int = GROUP_SIZE) -> list[list[str]]:
    """Contiguous groups of the sorted test files, so neighbours stay together."""
    ordered = sorted(files)
    return [ordered[start : start + size] for start in range(0, len(ordered), size)]


def backend_test_files() -> list[str]:
    return sorted(
        path.relative_to(BACKEND).as_posix()
        for path in BACKEND.glob("tests/**/test_*.py")
    )


def junit_summary(path: Path) -> dict:
    """Totals and the names of failing or skipped cases from one pytest junit file."""
    root = ElementTree.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    problems = []
    for suite in suites:
        for key in totals:
            totals[key] += int(suite.get(key, 0))
        for case in suite.iter("testcase"):
            for kind in ("failure", "error", "skipped"):
                if case.find(kind) is not None:
                    problems.append(
                        f"{kind}: {case.get('classname')}::{case.get('name')}"
                    )
    totals["passed"] = (
        totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"]
    )
    totals["problems"] = problems
    return totals


TEST_RUN = re.compile(r"(-m pytest\b|browser_check\.py)", re.IGNORECASE)


def overlapping(rows, me: int, workspace: Path = WORKSPACE) -> list[str]:
    """This project's own Python processes running pytest or the browser check.

    ``rows`` are (process id, executable path, command line). Shells that merely mention
    pytest, and other projects' test runs, are not this project's and are ignored.
    """
    root = str(workspace).replace("\\", "/").lower().rstrip("/") + "/"
    found = []
    for pid, executable, command in rows:
        path = (executable or "").replace("\\", "/").lower()
        if pid == me or not path.startswith(root):
            continue
        if Path(path).name.startswith("python") and TEST_RUN.search(command or ""):
            found.append(command)
    return found


def other_test_processes() -> list[str]:
    """Earlier test runs still using the test databases; overlaps cause false failures."""
    if os.name == "nt":
        output = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                (
                    "Get-CimInstance Win32_Process | "
                    "Select-Object ProcessId,ExecutablePath,CommandLine | ConvertTo-Json -Compress"
                ),
            ],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            check=True,
            creationflags=NO_WINDOW,
            timeout=60,
        ).stdout
        rows = [
            (row["ProcessId"], row.get("ExecutablePath"), row.get("CommandLine"))
            for row in json.loads(output)
        ]
    else:
        output = subprocess.run(
            ["ps", "-eo", "pid=,args="], capture_output=True, text=True, check=True
        ).stdout
        rows = []
        for line in output.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2:
                rows.append((int(parts[0]), parts[1].split(None, 1)[0], parts[1]))
    return overlapping(rows, os.getpid())


def port_open(port: int) -> bool:
    import socket

    with socket.socket() as connection:
        connection.settimeout(0.5)
        return connection.connect_ex(("127.0.0.1", port)) == 0


class Run:
    def __init__(self, directory: Path, state: dict, secrets: list[str]):
        self.directory, self.state, self.secrets = directory, state, secrets

    def save(self) -> None:
        temporary = self.directory / "state.json.tmp"
        temporary.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        os.replace(temporary, self.directory / "state.json")

    def passed(self, step: str) -> bool:
        return self.state["steps"].get(step, {}).get("status") == "passed"

    def record(self, step: str, status: str, **detail) -> None:
        self.state["steps"][step] = {"status": status, "finished_at": now(), **detail}
        self.save()
        print(
            f"[{step}] {status}"
            + (f": {detail.get('summary')}" if "summary" in detail else "")
        )

    def execute(
        self, label: str, command: list[str], cwd: Path, log: str, env=None
    ) -> int:
        """Run one command with no stdin, streaming redacted output to a log file."""
        with (self.directory / log).open("a", encoding="utf-8") as output:
            output.write(f"\n=== {label} at {now()}\n")
            output.flush()
            process = subprocess.Popen(
                command,
                cwd=cwd,
                env={**os.environ, "PYTHONUTF8": "1", **(env or {})},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=NO_WINDOW,
            )
            for line in process.stdout:
                output.write(redact(line, self.secrets))
                output.flush()
            code = process.wait()
            output.write(f"=== {label} exit={code}\n")
        return code


def preflight(run: Run, arguments) -> None:
    if git("status", "--porcelain"):
        raise CheckError(
            "Commit or stash every change first; checks must match one commit."
        )
    if git("rev-parse", "HEAD") != run.state["commit"]:
        raise CheckError("The commit changed during the run; start a new run.")
    others = other_test_processes()
    if others:
        raise CheckError(
            f"{len(others)} other test or browser process(es) are running; "
            "wait for them or stop them first."
        )
    status = run.execute(
        "database status",
        [PYTHON, "scripts/dev_database.py", "status"],
        WORKSPACE,
        "preflight.log",
    )
    if status:
        raise CheckError(
            "Start the project database first (scripts/dev_database.py start)."
        )
    if "browser" not in arguments.skip and not run.passed("browser"):
        busy = [port for port in (3000, 8100) if port_open(port)]
        if busy:
            raise CheckError(
                f"Ports {busy} are in use; stop the local preview before the browser step."
            )
    run.record("preflight", "passed", summary=f"commit {run.state['commit'][:12]}")


def ruff(run: Run) -> None:
    commands = (
        ("backend check", [PYTHON, "-m", "ruff", "check", "."], BACKEND),
        ("backend format", [PYTHON, "-m", "ruff", "format", "--check", "."], BACKEND),
        ("scripts check", [PYTHON, "-m", "ruff", "check", "scripts"], WORKSPACE),
    )
    failed = [
        label
        for label, command, cwd in commands
        if run.execute(label, command, cwd, "ruff.log")
    ]
    run.record(
        "ruff", "failed" if failed else "passed", summary=", ".join(failed) or "clean"
    )


def secrets(run: Run) -> None:
    code = run.execute(
        "secret scan", [PYTHON, "scripts/secret_scan.py"], WORKSPACE, "secrets.log"
    )
    run.record("secrets", "failed" if code else "passed", summary="see secrets.log")


def frontend(run: Run) -> None:
    node = shutil.which("node")
    if not node:
        raise CheckError("Node.js is required for the frontend checks.")
    commands = (
        ("lint", [node, "node_modules/eslint/bin/eslint.js", ".", "--max-warnings=0"]),
        ("types", [node, "node_modules/typescript/bin/tsc", "--noEmit"]),
        ("build", [node, "node_modules/next/dist/bin/next", "build"]),
    )
    for label, command in commands:
        if run.execute(label, command, FRONTEND, "frontend.log"):
            run.record("frontend", "failed", summary=f"{label} failed")
            return
    run.record("frontend", "passed", summary="lint, types and build")


def backend(run: Run) -> None:
    groups = run.state.setdefault("backend_groups", {})
    files = backend_test_files()
    plan = test_groups(files)
    if run.state.setdefault("backend_files", files) != files:
        raise CheckError("The test file list changed during the run; start a new run.")
    for index, group in enumerate(plan):
        key = str(index)
        if groups.get(key, {}).get("status") == "passed":
            continue
        report = run.directory / f"backend-{index:02d}.xml"
        report.unlink(missing_ok=True)
        print(f"[backend] group {index + 1}/{len(plan)}: {len(group)} files")
        code = run.execute(
            f"backend group {index}",
            [
                PYTHON,
                "-m",
                "pytest",
                "-q",
                "--tb=short",
                f"--junitxml={report}",
                *group,
            ],
            BACKEND,
            f"backend-{index:02d}.log",
        )
        summary = junit_summary(report) if report.exists() else None
        good = (
            code == 0
            and summary is not None
            and summary["tests"] > 0
            and not (summary["failures"] or summary["errors"] or summary["skipped"])
        )
        groups[key] = {
            "status": "passed" if good else "failed",
            "files": group,
            "exit": code,
            **(
                {k: v for k, v in summary.items()}
                if summary
                else {"problems": ["no report"]}
            ),
        }
        run.save()
        if not good:
            shown = "; ".join(groups[key]["problems"][:5])
            run.record(
                "backend", "failed", summary=f"group {index}: {shown or f'exit {code}'}"
            )
            return
    total = sum(groups[str(index)]["tests"] for index in range(len(plan)))
    run.record(
        "backend",
        "passed",
        summary=f"{total} cases passed in {len(plan)} groups, none failed or skipped",
        cases=total,
    )


def browser(run: Run) -> None:
    code = run.execute(
        "browser journeys",
        [PYTHON, "scripts/browser_check.py"],
        WORKSPACE,
        "browser.log",
    )
    text = (run.directory / "browser.log").read_text(encoding="utf-8", errors="replace")
    found = re.findall(r"(\d+) passed", text)
    summary = f"{found[-1]} journeys passed" if found and not code else f"exit {code}"
    run.record("browser", "failed" if code else "passed", summary=summary)


def reports(run: Run) -> None:
    retention = run.execute(
        "retention report",
        [PYTHON, "scripts/retention_worker.py", "--report"],
        WORKSPACE,
        "reports.log",
    )
    operations = run.execute(
        "operations check",
        [PYTHON, "scripts/ops_check.py", "--no-backups"],
        WORKSPACE,
        "reports.log",
    )
    # Attention (exit 1) on the development database is reported, not a code failure.
    failed = retention != 0 or operations == 2
    run.record(
        "reports",
        "failed" if failed else "passed",
        summary=f"retention exit {retention}, operations exit {operations}",
    )


def open_run(arguments, commit: str, secrets: list[str]) -> Run:
    RUNS.mkdir(parents=True, exist_ok=True)
    if arguments.resume:
        candidates = sorted(
            (path for path in RUNS.iterdir() if (path / "state.json").is_file()),
            key=lambda path: path.name,
        )
        for directory in reversed(candidates):
            state = json.loads((directory / "state.json").read_text(encoding="utf-8"))
            if state.get("commit") == commit:
                print(f"Resuming {directory.name}")
                return Run(directory, state, secrets)
        print("No earlier run for this commit; starting a new one.")
    name = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{commit[:8]}"
    directory = RUNS / name
    directory.mkdir()
    state = {"commit": commit, "started_at": now(), "steps": {}}
    run = Run(directory, state, secrets)
    run.save()
    print(f"Release check {name}")
    return run


def main(arguments) -> int:
    commit = git("rev-parse", "HEAD")
    run = open_run(arguments, commit, redactions())
    # Preflight always runs again so a resumed run still checks the tree and processes.
    run.state["steps"].pop("preflight", None)
    work = {
        "preflight": lambda: preflight(run, arguments),
        "ruff": lambda: ruff(run),
        "secrets": lambda: secrets(run),
        "frontend": lambda: frontend(run),
        "backend": lambda: backend(run),
        "browser": lambda: browser(run),
        "reports": lambda: reports(run),
    }
    for step in STEPS:
        if step in arguments.skip:
            run.state["steps"][step] = {"status": "skipped", "finished_at": now()}
            run.save()
            print(f"[{step}] skipped on request (not a pass)")
            continue
        if run.passed(step):
            print(f"[{step}] already passed in this run")
            continue
        work[step]()
        if not run.passed(step):
            break
    unchanged = git("rev-parse", "HEAD") == commit and not git("status", "--porcelain")
    if not unchanged:
        run.record("final", "failed", summary="the tree changed during the run")
    steps = run.state["steps"]
    complete = unchanged and all(
        steps.get(step, {}).get("status") == "passed" for step in STEPS
    )
    run.state["finished_at"], run.state["complete"] = now(), complete
    run.save()
    print(f"Logs: {run.directory}")
    print(
        "All release checks passed."
        if complete
        else "Release checks are not all passed."
    )
    return 0 if complete else 1


if __name__ == "__main__":
    # Progress lines appear at once even when output goes to a file someone is watching.
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--resume", action="store_true", help="Continue the newest run for this commit"
    )
    parser.add_argument(
        "--skip",
        action="append",
        default=[],
        choices=STEPS[1:],
        help="Skip a step (recorded as skipped, never as passed); repeatable",
    )
    from keep_awake import keep_awake

    try:
        # Long runs must not be cut by idle standby (lid and power button still work).
        with keep_awake():
            code = main(parser.parse_args())
        raise SystemExit(code)
    except CheckError as error:
        print(f"Release check stopped: {error}", file=sys.stderr)
        raise SystemExit(2) from None
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        print(f"Release check could not run ({type(error).__name__}).", file=sys.stderr)
        raise SystemExit(2) from None
