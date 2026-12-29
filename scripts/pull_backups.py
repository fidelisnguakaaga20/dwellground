"""Keep encrypted copies of the server's nightly backups on this laptop (decision 195).

The server seals each nightly live-test snapshot to this laptop's public key; it never
holds the private key, so it cannot read its own copies. This tool downloads new copies,
checks their digests against the server's, opens every one with the private key to prove
it can be restored, and keeps 35 days.

  setup     create the backup key once and send only the public key to the server
  pull      download, check and keep the encrypted copies (run daily)
  schedule  ask Windows to run "pull" daily and at sign-in, catching up after sleep

Prints names and counts only, never keys, passphrases or contents.
"""

import argparse
import hashlib
import os
import secrets
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "scripts"))

import offsite_backup

SERVER = "ops@178.62.31.93"
SSH_KEY = Path.home() / ".ssh" / "dwellground"
REMOTE = "/srv/dwellground/app/.local/live-test"
LOCAL = WORKSPACE / ".local" / "server-backups"
KEYS = WORKSPACE / ".local" / "server-backup-key"
PRIVATE = KEYS / "backup.key"
PUBLIC = KEYS / "backup.pub"
PASSPHRASE = KEYS / "passphrase.txt"
KEEP_DAYS = 35
TASK = "DWELLGROUND backup download"
# 29 December 2026: the run at wake-up found no internet yet and gave up; wait and retry.
TRIES = 5
RETRY_WAIT_SECONDS = 120
SSH_CONNECTION_FAILED = 255


def ssh_program():
    for candidate in (shutil.which("ssh"), "C:/Program Files/Git/usr/bin/ssh.exe"):
        if candidate and Path(candidate).exists():
            return candidate
    raise offsite_backup.Refused("No ssh program found.")


def remote(command, *, stdin=None):
    """Run one fixed command on the server; output is returned as bytes.

    A failed connection (no internet yet after waking, a server restart) is retried a few
    times; a refused step is not.
    """
    for attempt in range(1, TRIES + 1):
        result = subprocess.run(
            [ssh_program(), "-i", str(SSH_KEY), "-o", "BatchMode=yes",
             "-o", "ConnectTimeout=20", SERVER, command],
            input=stdin,
            capture_output=True,
            check=False,
            timeout=30 * 60,
        )
        if result.returncode != SSH_CONNECTION_FAILED or attempt == TRIES:
            break
        minutes = RETRY_WAIT_SECONDS // 60
        print(f"The server could not be reached; trying again in {minutes} minutes.")
        sys.stdout.flush()
        time.sleep(RETRY_WAIT_SECONDS)
    if result.returncode != 0:
        raise offsite_backup.Refused("The server could not be reached or refused the step.")
    return result.stdout


def setup():
    if PRIVATE.exists() or PUBLIC.exists() or PASSPHRASE.exists():
        raise offsite_backup.Refused("A backup key already exists; nothing was replaced.")
    KEYS.mkdir(parents=True, exist_ok=True)
    passphrase = secrets.token_urlsafe(32)
    offsite_backup.write_new(PASSPHRASE, (passphrase + "\n").encode())
    key = offsite_backup.keygen(PRIVATE, PUBLIC, passphrase.encode())
    remote(
        f"sudo -u dwellground tee {REMOTE}/offsite-public.key >/dev/null",
        stdin=PUBLIC.read_bytes(),
    )
    print(f"Backup key created (fingerprint {key}); only the public key was sent.")
    print(f"Copy the folder {KEYS.relative_to(WORKSPACE).as_posix()} to a USB stick too.")
    return 0


def listing():
    """name -> sha256 of the encrypted copies on the server."""
    output = remote(
        f"sudo sh -c 'cd {REMOTE}/offsite 2>/dev/null && sha256sum -- *.dgbk 2>/dev/null' || true"
    ).decode("ascii", "replace")
    found = {}
    for line in output.splitlines():
        digest, _, name = line.partition("  ")
        if offsite_backup.ARCHIVE_NAME.fullmatch(name) and len(digest) == 64:
            found[name] = digest
    return found


def pull():
    LOCAL.mkdir(parents=True, exist_ok=True)
    incoming = LOCAL / ".incoming"
    shutil.rmtree(incoming, ignore_errors=True)
    incoming.mkdir()
    passphrase = offsite_backup.read_passphrase(PASSPHRASE)
    new = 0
    try:
        for name, digest in sorted(listing().items()):
            if (LOCAL / name).exists():
                continue
            data = remote(f"sudo cat -- {REMOTE}/offsite/{name}")
            if hashlib.sha256(data).hexdigest() != digest:
                raise offsite_backup.Refused(f"{name} changed in transit; it was not kept.")
            staged = incoming / name
            offsite_backup.write_new(staged, data)
            checked = offsite_backup.verify(staged, PRIVATE, passphrase)
            os.replace(staged, LOCAL / name)
            new += 1
            print(f"Kept {name}: opens, {checked['files']} files match.")
    finally:
        shutil.rmtree(incoming, ignore_errors=True)
    kept = offsite_backup.prune(LOCAL, KEEP_DAYS, True)
    print(f"{new} new copies; {kept['kept']} kept on this laptop, {kept['expired']} expired.")
    if kept["kept"] == 0:
        raise offsite_backup.Refused("No backup copies exist on this laptop yet.")
    return 0


def schedule():
    log = WORKSPACE / ".cache" / "backup-pull.log"
    log.parent.mkdir(exist_ok=True)
    action = (
        f'/c ""{sys.executable}" "{Path(__file__).resolve()}" pull >> "{log}" 2>&1"'
    )
    script = (
        f"$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument '{action}' "
        f"-WorkingDirectory '{WORKSPACE}'; "
        "$t = @((New-ScheduledTaskTrigger -Daily -At 10am), (New-ScheduledTaskTrigger -AtLogOn "
        "-User $env:USERNAME)); "
        "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries "
        "-DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1); "
        f"Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Settings $s "
        "-Force | Out-Null"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise offsite_backup.Refused("Windows did not accept the scheduled task.")
    print(f'Windows will run "pull" daily at 10:00 and at sign-in ("{TASK}").')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("setup", "pull", "schedule"))
    arguments = parser.parse_args(argv)
    if arguments.command == "pull":
        print(f"--- {datetime.now():%d %B %Y %H:%M}")
    try:
        return {"setup": setup, "pull": pull, "schedule": schedule}[arguments.command]()
    except (offsite_backup.Refused, OSError, subprocess.TimeoutExpired) as error:
        message = str(error) if isinstance(error, offsite_backup.Refused) else type(error).__name__
        print(f"Refused: {message}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
