"""Report whether any configured secret value appears in tracked files or git history.

Prints only setting names and file paths, never secret values. Exit 0 when nothing is
found, 1 when a value is found (F30 release check, decision 158).
"""

import subprocess
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.core.config import Settings
from sqlalchemy.engine import make_url

MINIMUM = 6


def configured_secrets(settings) -> list[tuple[str, str]]:
    found = []
    for field in type(settings).model_fields:
        value = getattr(settings, field)
        if hasattr(value, "get_secret_value") and value.get_secret_value():
            raw = value.get_secret_value()
            found.append((field, raw))
            if "://" in raw:
                password = make_url(raw).password
                if password:
                    found.append((field + " password", password))
    return [(name, value) for name, value in found if len(value) >= MINIMUM]


def main() -> int:
    secrets = configured_secrets(Settings())
    history = subprocess.run(
        ["git", "log", "-p", "--all"],
        cwd=WORKSPACE,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        check=True,
    ).stdout
    tracked = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=WORKSPACE,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        check=True,
    ).stdout.split("\0")
    tracked = [path for path in tracked if path]
    problems = []
    for name, value in secrets:
        if value in history:
            problems.append(f"found in history: {name}")
    for path in tracked:
        try:
            text = (WORKSPACE / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for name, value in secrets:
            if value in text:
                problems.append(f"found in tracked file {path}: {name}")
    for line in problems:
        print(line)
    print(
        f"Checked {len(secrets)} configured secret values against {len(tracked)} tracked "
        f"files and full history: {'problem found' if problems else 'none found'}"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
