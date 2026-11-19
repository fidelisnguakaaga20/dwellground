"""Write the systemd units that keep the live test running on a Linux server (decision 187).

Run on the server as the service account, from the checked-out project:

    .venv/bin/python scripts/server_units.py --user dwellground

It checks the live-test settings and the web build exactly as `live_test.py start` does,
writes the runtime settings (the live-test settings without the schema owner's address)
and writes unit files into ignored .local/server/systemd/. An administrator then copies
them into /etc/systemd/system, so root never runs code from the project folder.

The units start the same programs as `live_test.py start` (decision 168): API, web app,
media and notice workers on 127.0.0.1 only, plus the project's own PostgreSQL cluster,
the retention schedule (at boot and daily) and a nightly checked live-test snapshot.
Every program restarts after a failure and after a reboot. Nothing listens beyond
127.0.0.1; a Cloudflare tunnel is the only way in. Prints file names, never secrets.
"""

import argparse
import shlex
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "scripts"))

import dev_database
import live_servers
import live_test

OUTPUT = WORKSPACE / ".local/server/systemd"
PG_BIN = Path("/usr/lib/postgresql/18/bin")
PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
# The only folders the programs may write; the code itself stays read-only.
WRITABLE = (".local", ".cache", "frontend/.next/cache")

HARDENING = """\
NoNewPrivileges=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectSystem=strict
ProtectHome=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
RestrictSUIDSGID=yes
RestrictRealtime=yes
RestrictNamespaces=yes
LockPersonality=yes
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
UMask=0077
"""


def command(arguments):
    return " ".join(shlex.quote(str(part)) for part in arguments)


def environment(user):
    """The launcher's environment, from a clean base: no DWELLGROUND_ value but the file."""
    base = {"PATH": PATH, "HOME": f"/srv/{user}", "LANG": "C.UTF-8"}
    values = live_servers.child_environment(base)
    return "".join(
        f"Environment={shlex.quote(f'{key}={value}')}\n"
        for key, value in sorted(values.items())
    )


def service(description, user, body, *, after=(), requires=(), install=True):
    writable = " ".join(str(WORKSPACE / folder) for folder in WRITABLE)
    unit = f"[Unit]\nDescription=DWELLGROUND live test: {description}\n"
    if after:
        unit += f"After={' '.join(after)}\n"
    if requires:
        unit += f"Requires={' '.join(requires)}\n"
    unit += (
        f"\n[Service]\nUser={user}\nGroup={user}\n"
        f"WorkingDirectory={WORKSPACE}\n{body}"
        f"ReadWritePaths={writable}\n{HARDENING}"
    )
    if install:
        unit += "\n[Install]\nWantedBy=multi-user.target\n"
    return unit


def timer(description, schedule):
    return (
        f"[Unit]\nDescription=DWELLGROUND live test: {description}\n\n"
        f"[Timer]\n{schedule}Persistent=true\nRandomizedDelaySec=300\n\n"
        "[Install]\nWantedBy=timers.target\n"
    )


def units(user, pg_bin=PG_BIN):
    """Unit name -> content. Pure: reads nothing but the launcher's command lines."""
    plan = live_servers.commands()
    env = environment(user)
    python = sys.executable
    database = "dwellground-database.service"
    api = "dwellground-api.service"

    def program(kind):
        arguments, directory = plan[kind]
        return f"WorkingDirectory={directory}\nExecStart={command(arguments)}\n"

    always = "Restart=always\nRestartSec=5\n"
    result = {
        database: service(
            "PostgreSQL cluster on 127.0.0.1:15432",
            user,
            "Type=notify\n"
            f"ExecStart={command([f'{pg_bin.as_posix()}/postgres', '-D', dev_database.DATA, '-h', '127.0.0.1', '-p', dev_database.PORT])}\n"
            "ExecReload=/bin/kill -HUP $MAINPID\n"
            "KillMode=mixed\nKillSignal=SIGINT\nTimeoutSec=300\n" + always,
            after=("network.target",),
        ),
        api: service(
            "API on 127.0.0.1:8100",
            user,
            env + program("api") + always,
            after=(database,),
            requires=(database,),
        ),
        "dwellground-web.service": service(
            "website on 127.0.0.1:3000",
            user,
            env + program("web") + always,
            after=(api,),
            requires=(api,),
        ),
    }
    for kind, script, label in (
        ("media", "media_worker.py", "photo worker"),
        ("notices", "notification_worker.py", "notice worker"),
    ):
        check = command([python, WORKSPACE / "scripts" / script, "--check"])
        result[f"dwellground-{kind}.service"] = service(
            label,
            user,
            env + f"ExecStartPre={check}\n" + program(kind) + always,
            after=(database,),
            requires=(database,),
        )
    retention = command([python, WORKSPACE / "scripts/retention_worker.py"])
    result["dwellground-retention.service"] = service(
        "retention schedule (decision 150)",
        user,
        env + f"Type=oneshot\nExecStart={retention}\n",
        after=(database,),
        requires=(database,),
        install=False,
    )
    result["dwellground-retention.timer"] = timer(
        "retention schedule at boot and daily",
        "OnBootSec=10min\nOnCalendar=*-*-* 04:15\n",
    )
    # The backup tool reads the live-test file itself; it gets no settings file.
    backup = command([python, WORKSPACE / "scripts/live_test.py", "backup"])
    result["dwellground-backup.service"] = service(
        "nightly checked live-test snapshot",
        user,
        f"Environment=PATH={pg_bin.as_posix()}:{PATH}\nEnvironment=LANG=C.UTF-8\n"
        f"Type=oneshot\nTimeoutStartSec=3h\nExecStart={backup}\n",
        after=(database,),
        requires=(database,),
        install=False,
    )
    result["dwellground-backup.timer"] = timer(
        "nightly checked live-test snapshot", "OnCalendar=*-*-* 02:30\n"
    )
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--user", required=True)
    parser.add_argument("--pg-bin", default=str(PG_BIN))
    arguments = parser.parse_args(argv)
    found = live_test.problems()
    if found:
        raise RuntimeError(
            "The live-test settings would not start: " + "; ".join(found)
        )
    live_servers.check_built_web()
    live_test.private_write(
        live_servers.RUNTIME, live_servers.runtime_settings(live_test.read_env())
    )
    (WORKSPACE / "frontend/.next/cache").mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    written = units(arguments.user, Path(arguments.pg_bin))
    for name, content in written.items():
        (OUTPUT / name).write_text(content, encoding="utf-8")
    print(f"Wrote {len(written)} units to {OUTPUT.relative_to(WORKSPACE).as_posix()}/:")
    for name in written:
        print(f"  {name}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError) as error:
        print(
            f"Server units not written ({type(error).__name__}): {error}",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
