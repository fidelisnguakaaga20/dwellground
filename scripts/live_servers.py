"""Start, stop and report the live-test servers on this machine only (F30, decision 168).

Used through `live_test.py start | stop | status`. The API, web app and workers listen
only on 127.0.0.1 and read only the live-test settings, never backend/.env. Nothing is
reachable from outside until the founder starts a tunnel. Prints states, never secrets.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.core.config import SETTINGS_FILE_VARIABLE

FOLDER = WORKSPACE / ".local/live-test"
RUNTIME = FOLDER / "runtime.env"
STATE = FOLDER / "servers.json"
LOGS = FOLDER / "logs"
HOST = "127.0.0.1"
API_PORT, WEB_PORT = 8100, 3000
WEB = f"http://{HOST}:{WEB_PORT}"
# The schema owner's address stays with the account tools; servers never get it.
OWNER_ONLY = {"DWELLGROUND_MIGRATION_DATABASE_URL"}
ROUTES = WORKSPACE / "frontend/.next/routes-manifest.json"
WINDOWS = os.name == "nt"


def runtime_settings(content):
    """The live-test settings without the schema owner's address."""
    kept = [
        line
        for line in content.splitlines()
        if line.split("=", 1)[0].strip() not in OWNER_ONLY
    ]
    return "\n".join(kept) + "\n"


def child_environment(base=None, settings_file=RUNTIME):
    """Drop every DWELLGROUND_ value, so only the live-test settings file applies."""
    base = os.environ if base is None else base
    environment = {
        key: value
        for key, value in base.items()
        if not key.upper().startswith("DWELLGROUND_")
    }
    environment.update(
        {
            SETTINGS_FILE_VARIABLE: str(settings_file),
            "BACKEND_ORIGIN": f"http://{HOST}:{API_PORT}",
            "NEXT_TELEMETRY_DISABLED": "1",
            "PYTHONUNBUFFERED": "1",
        }
    )
    return environment


def built_api_targets(path=ROUTES):
    """Where the built web app sends /api/v1 requests; fixed when the app is built."""
    if not path.exists():
        raise RuntimeError("Build the web app first (see README).")
    rewrites = json.loads(path.read_text(encoding="utf-8")).get("rewrites", [])
    if isinstance(rewrites, dict):
        rewrites = [item for group in rewrites.values() for item in group]
    return {item.get("destination") for item in rewrites if "/api/v1" in item["source"]}


def check_built_web(path=ROUTES):
    if built_api_targets(path) != {f"http://{HOST}:{API_PORT}/api/v1/:path*"}:
        raise RuntimeError(
            "The built web app sends API requests elsewhere; rebuild it without "
            "BACKEND_ORIGIN set."
        )


def port_in_use(port):
    with socket.socket() as connection:
        return connection.connect_ex((HOST, port)) == 0


def commands():
    python = sys.executable
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node is not installed.")
    return {
        "api": (
            [
                python,
                "-m",
                "uvicorn",
                "app.main:app",
                "--app-dir",
                "backend",
                "--host",
                HOST,
                "--port",
                str(API_PORT),
                "--timeout-keep-alive",
                "75",
                # The visitor address comes only from CF-Connecting-IP via loopback
                # (decision 165), never from X-Forwarded-For.
                "--no-proxy-headers",
                "--no-server-header",
            ],
            WORKSPACE,
        ),
        "web": (
            [
                node,
                str(WORKSPACE / "frontend/node_modules/next/dist/bin/next"),
                "start",
                "--hostname",
                HOST,
                "--port",
                str(WEB_PORT),
                # Outlast the tunnel's idle connections (cloudflared keeps them 90 s) so it
                # never reuses one the web server is closing (decision 221, like 164).
                "--keepAliveTimeout",
                "120000",
            ],
            WORKSPACE / "frontend",
        ),
        "media": ([python, str(WORKSPACE / "scripts/media_worker.py")], WORKSPACE),
        "notices": (
            [python, str(WORKSPACE / "scripts/notification_worker.py")],
            WORKSPACE,
        ),
    }


MARKERS = {
    "api": "uvicorn",
    "web": "next",
    "media": "media_worker.py",
    "notices": "notification_worker.py",
}


def command_line(pid):
    if WINDOWS:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=45,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.stdout.strip()
    try:
        raw = Path(f"/proc/{int(pid)}/cmdline").read_bytes()
    except OSError:
        return ""
    return raw.replace(b"\0", b" ").decode("utf-8", "replace").strip()


def ours(pid, kind):
    """True only when the process is still the one this tool started."""
    line = command_line(pid).lower()
    return bool(line) and str(WORKSPACE).lower() in line and MARKERS[kind] in line


def end(pid):
    if WINDOWS:
        subprocess.run(
            ["taskkill", "/PID", str(int(pid)), "/T", "/F"],
            capture_output=True,
            check=False,
            timeout=30,
        )
    else:
        import signal

        try:
            os.killpg(int(pid), signal.SIGTERM)
        except ProcessLookupError:
            pass


def read_state():
    if not STATE.exists():
        return None
    return json.loads(STATE.read_text(encoding="utf-8"))


def running(state):
    return {
        kind: pid
        for kind, pid in (state or {}).get("processes", {}).items()
        if ours(pid, kind)
    }


def http_status(url):
    try:
        with urlopen(url, timeout=5) as response:
            return response.status, response.read().decode("utf-8")
    except HTTPError as error:
        return error.code, ""


def wait_ready(url, process, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                "A live-test server stopped while starting; see its log."
            )
        try:
            if http_status(url)[0] == 200:
                return
        except (OSError, URLError):
            pass
        time.sleep(0.5)
    raise RuntimeError("A live-test server did not start in time; see its log.")


def run_step(arguments, log):
    result = subprocess.run(
        [sys.executable, *arguments],
        cwd=WORKSPACE,
        env=child_environment(),
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        check=False,
        timeout=900,
    )
    if result.returncode != 0:
        raise RuntimeError("A live-test worker check failed; see logs/start.log.")


def start(private_write, read_env, problems):
    found = problems()
    if found:
        raise RuntimeError(
            "The live-test settings would not start: " + "; ".join(found)
        )
    if running(read_state()):
        raise RuntimeError("The live test is already running; run status or stop.")
    if port_in_use(API_PORT) or port_in_use(WEB_PORT):
        raise RuntimeError(
            f"Ports {WEB_PORT} and {API_PORT} must be free; stop the development "
            "preview first."
        )
    check_built_web()
    private_write(RUNTIME, runtime_settings(read_env()))
    LOGS.mkdir(parents=True, exist_ok=True)
    plan = commands()
    started_at = datetime.now(UTC).isoformat()
    with (LOGS / "start.log").open("w", encoding="utf-8") as log:
        for worker in (
            "media_worker.py",
            "notification_worker.py",
            "retention_worker.py",
        ):
            run_step([str(WORKSPACE / "scripts" / worker), "--check"], log)
        # Apply the retention schedule once at each start (decision 150).
        run_step([str(WORKSPACE / "scripts/retention_worker.py")], log)
    processes, handles = {}, []
    flags = (
        {"creationflags": subprocess.CREATE_NO_WINDOW}
        if WINDOWS
        else {"start_new_session": True}
    )
    try:
        for kind, (command, directory) in plan.items():
            handle = (LOGS / f"{kind}.log").open("w", encoding="utf-8")
            handles.append(handle)
            processes[kind] = subprocess.Popen(
                command,
                cwd=directory,
                env=child_environment(),
                stdin=subprocess.DEVNULL,
                stdout=handle,
                stderr=subprocess.STDOUT,
                **flags,
            )
        wait_ready(f"http://{HOST}:{API_PORT}/api/v1/health/ready", processes["api"])
        wait_ready(WEB, processes["web"])
        status, body = http_status(WEB + "/api/v1/health/ready")
        if status != 200 or json.loads(body).get("status") != "ready":
            raise RuntimeError("The web app could not reach the live-test API.")
        time.sleep(2)
        if any(process.poll() is not None for process in processes.values()):
            raise RuntimeError(
                "A live-test worker stopped after starting; see its log."
            )
        state = {
            "started_at": started_at,
            "address": WEB,
            "processes": {kind: process.pid for kind, process in processes.items()},
        }
        private_write(STATE, json.dumps(state, indent=2) + "\n")
    except BaseException:
        for process in processes.values():
            if process.poll() is None:
                end(process.pid)
        raise
    finally:
        for handle in handles:
            handle.close()


def stop():
    state = read_state()
    alive = running(state)
    for kind in ("web", "api", "media", "notices"):
        if kind in alive:
            end(alive[kind])
    if state is not None:
        STATE.unlink()
    return sorted(alive)


def status():
    state = read_state()
    alive = running(state)
    ready = False
    if alive:
        try:
            code, body = http_status(WEB + "/api/v1/health/ready")
            ready = code == 200 and json.loads(body).get("status") == "ready"
        except (OSError, URLError, ValueError):
            ready = False
    return {
        "running": sorted(alive),
        "stopped": sorted(set(MARKERS) - set(alive)) if state else sorted(MARKERS),
        "ready": ready,
        "started_at": (state or {}).get("started_at"),
    }
