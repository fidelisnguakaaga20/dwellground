# Incident runbooks

For whoever runs the DWELLGROUND server: today the founder, later named operators. Each runbook gives the steps in order: **notice**, **contain**, **fix**, **check**, **record**. Staff account problems inside the app (lost phone, someone leaving, suspected takeover) are in [Staff operations](STAFF_OPERATIONS.md).

Status: written in the fifth F30 delivery (decision 161); session and MFA-key tools added in the sixth (decision 162). The commands are tested on this project's local cluster. The pilot server does not exist yet, so its service names (`dwellground-api`, `dwellground-web`, `dwellground-media-worker`, `dwellground-notification-worker`) are proposals from [F30 readiness](F30_PRODUCTION_READINESS.md). Several tools still refuse anything except the local project cluster; the production-settings delivery adapts them for the pilot server. Every step below that needs that work is marked **(after production settings)**.

Commands use the project's virtual environment. On Windows: `.\.venv\Scripts\python.exe`. On the Linux server: `.venv/bin/python`. Below it is written `python`.

## Rules for every incident

1. **People first.** If personal data may have been exposed, follow [Suspected data breach](#suspected-data-breach) as well as the technical runbook.
2. **Never delete to fix.** Keep damaged databases, files, logs and backups until the incident is closed. Never overwrite live files with restored ones. Never drop a database to make room.
3. **Never paste secrets.** Commands and logs here print counts, names and digests only. Do not paste database URLs, passwords, keys or raw driver errors into chats, tickets or email.
4. **Write it down while it happens:** when it was noticed, what was seen, each action and its time, and when service returned. Use the incident record at the end.
5. **Ask before spending money or contacting outside parties** (providers, the regulator, users), unless the breach runbook's clock requires it. In that case the founder decides.

## First look (every incident)

```
python scripts/ops_check.py --api https://<origin> --offsite <backup-folder>
```

- Exit 0: all well. Exit 1: attention lines say what is wrong. Exit 2: the check could not run; usually the database is down.
- `--json` gives the same counts for monitoring.
- For the live test (decision 170): `python scripts/live_test.py health --offsite <live-test-backup-folder>`, the same check on the live-test database, its snapshots and the API on loopback.
- Health endpoints: `/api/v1/health/live` answers when the API process runs; `/api/v1/health/ready` also needs the database reachable with current migrations.

| What you see | Go to |
|---|---|
| `live` fails | [Site down](#site-down) |
| `live` passes, `ready` fails, or exit 2 | [Database unreachable](#database-unreachable) |
| "stuck after their lease ended", "waiting more than 30 minutes", "failed in the last 24 hours" | [Stuck or failed jobs](#stuck-or-failed-jobs) |
| "blocked" | [Scanner down](#scanner-down) |
| "backup" or "off-device backup" | [Backup missing or old](#backup-missing-or-old) |
| "retention" | [Retention job stopped](#retention-job-stopped) |

## Site down

1. **Notice:** the uptime monitor alerts, or `/api/v1/health/live` does not answer.
2. **Contain:** nothing to contain unless an attack is suspected. If so, see [Suspected data breach](#suspected-data-breach).
3. **Fix:**
   - Check the server is reachable and has free disk: `df -h`. A full disk stops PostgreSQL and the API; see [Disk full](#disk-full).
   - Check the service states: `systemctl status dwellground-api dwellground-web` and the reverse proxy.
   - Read the last lines of the failed service's log: `journalctl -u dwellground-api -n 100`. Do not paste raw database errors anywhere; they can contain credentials.
   - Restart the failed service only: `systemctl restart dwellground-api`.
   - If it fails again straight after a release, see [Bad release](#bad-release).
4. **Check:** `live` and `ready` answer; `ops_check.py` exits 0; the home page and sign-in load on a phone.
5. **Record:** times, the cause and the restart.

## Database unreachable

1. **Notice:** `ready` fails or `ops_check.py` exits 2.
2. **Contain:** stop the workers so they do not pile up retries: `systemctl stop dwellground-media-worker dwellground-notification-worker`.
3. **Fix, in this order:**
   - **Disk:** `df -h`. If full, see [Disk full](#disk-full).
   - **Service:** `systemctl status postgresql` and its log. Locally: `python scripts/dev_database.py status`, then `start` (needed after every laptop restart).
   - **Migrations:** if PostgreSQL runs but `ready` reports old migrations, a release stopped part-way. Apply them as the owner: `python -m alembic -c backend/alembic.ini upgrade head` (it uses `DWELLGROUND_MIGRATION_DATABASE_URL`).
   - **Damage:** only if PostgreSQL reports corrupted data, or rows are wrong after a mistake, restore from the latest backup. See [Restore from backup](#restore-from-backup). A restart or a full disk is not damage.
4. **Check:** `ready` answers, `ops_check.py` exits 0, then start the workers again.
5. **Record.**

## Restore from backup

Use this when the database or private files are damaged or lost. Target: service back within **8 hours** (SRS section 40), with at most 24 hours of data lost.

### Time budget

| Step | Budget | Measured locally (7 November 2026) |
|---|---|---|
| Decide to restore, stop services | 30 min | - |
| New server, if the old one is lost (provision, firewall, install) | 3 h | not measured; no server yet |
| Download the newest encrypted copy from the backup provider | 1 h | not measured; no provider yet |
| Decrypt (`offsite_backup.py restore`) | 15 min | 1 s for 1.6 MB |
| Restore database and media into fresh copies and check them (`recovery_audit.py --restore-snapshot`) | 1 h | 3.6 s for 91 tables, 37 rows, 0 media files |
| Switch over, privacy sweep, start services | 1 h | not measured; switch-over is manual |
| Check and watch | 30 min | - |
| **Total** | **about 7 h 15 min** | **16 s** for snapshot, encryption, decryption and checked restore |

The local numbers prove the steps work end to end. They do **not** prove the 8-hour target: the local data is tiny. F31 repeats the drill with the 10,000-listing test dataset, and the founder's first real restore drill on the pilot server times every row. Each database tool step stops after 2 hours, so one stuck step cannot use up the whole target.

### Steps

1. **Contain:** stop the API, web and workers. Put up the maintenance page at the reverse proxy if one exists. Keep the damaged database and files untouched for investigation.
2. **Get the copy:** download the newest `.dgbk` file from the backup provider into the snapshots' sibling folder. Copies older than the damage may be needed if the damage started earlier than noticed.
3. **Decrypt** on a machine that holds the private key. Never put the private key on the server permanently:
   ```
   python scripts/offsite_backup.py restore --archive <file>.dgbk --private-key <key-file>
   ```
   It asks for the passphrase, refuses an altered, cut-off or renamed copy, and writes to `.local/recovery/restored-<snapshot>-<id>`.
4. **Restore and check:**
   ```
   python scripts/recovery_audit.py --restore-snapshot .local/recovery/restored-<snapshot>-<id> --keep
   ```
   It checks every file digest, creates a **new** `dwellground_recovery_<id>` database (never overwrites one), restores the dump, compares table and row counts with the backup's own record, runs the history integrity checks, restores media into a fresh drill folder and confirms every media reference. It prints counts and timings only. Without `--keep` it is a drill and removes the database afterwards; with `--keep` it keeps the database only if every check passed. **(After production settings:** today it accepts only the local project cluster.)
5. **Switch over** (manual today):
   - Rename, never drop, the damaged database: `ALTER DATABASE dwellground RENAME TO dwellground_damaged_<date>;`
   - Rename the recovery database to the service name: `ALTER DATABASE dwellground_recovery_<id> RENAME TO dwellground;` (both need no open connections).
   - The restore keeps no privileges, so give the application and read-only roles their rights again: `python scripts/database_roles.py sql --database dwellground` prints the statements; run them as the owner.
   - If the output said `"schema_current": false`, apply migrations as the owner: `python -m alembic -c backend/alembic.ini upgrade head`.
   - Media: only if the live private folders are empty or lost, move the drill folder's `originals` and `derivatives` into place. Never copy over existing files.
6. **Privacy sweep before reopening:** files deleted under the retention schedule after the backup was taken are recorded, so run `python scripts/retention_worker.py` once. It removes restored copies of anything already due. Then run `python scripts/retention_worker.py --report` and check it shows nothing overdue.
7. **Check:** `ops_check.py` exits 0; `ready` answers; sign in as a test staff account and an ordinary account; open one listing and one private photo.
8. **Tell people:** if data was lost (up to 24 hours), tell affected users what to re-enter. Changes after the backup are gone: new accounts, listings, enquiries and viewing requests. The founder approves the wording.
9. **Record** the time of each step, against the budget above.

## Stuck or failed jobs

1. **Notice:** `ops_check.py` reports a queue "stuck after their lease ended" (15 minutes past the lease), "waiting more than 30 minutes" or "failed in the last 24 hours".
2. **Fix:**
   - **Stuck or overdue:** a worker is not running. `systemctl status dwellground-media-worker dwellground-notification-worker`; restart the stopped one. Stuck leases expire by themselves and the work is picked up again. Do not edit job rows by hand.
   - **Worker refuses to start:** run its check: `python scripts/media_worker.py --check` or `python scripts/notification_worker.py --check`. Fix the setting it names.
   - **Failed notices** (email or SMS): an MFA administrator with the notice-operations duty opens the failed delivery list and retries; each delivery can be retried at most 3 times. If many fail together, the email or SMS provider is probably down; wait for it and retry later.
   - **Failed photo or document work:** the owner sees the failure and can upload again. Many failures together usually mean the scanner; see [Scanner down](#scanner-down).
3. **Check:** `ops_check.py` exits 0 within 30 minutes.
4. **Record.**

## Scanner down

1. **Notice:** `ops_check.py` reports "blocked", or owners report uploads waiting.
2. **Contain:** nothing to do. Uploads fail closed by design: no unscanned file is ever shown. Never switch scanning off or mark files clean by hand.
3. **Fix:** check the scanner service and its signature updates (`systemctl status clamav-daemon clamav-freshclam`); restart it; free disk space if the signature update failed for that reason.
4. **Check:** blocked work resumes by itself; "blocked" clears in `ops_check.py`.
5. **Record.**

## Backup missing or old

1. **Notice:** `ops_check.py` reports "backup: no sealed snapshot found", "backup: newest snapshot is N hours old", or an "off-device backup:" line.
2. **Fix:**
   - Run the nightly steps by hand, in order:
     1. `python scripts/recovery_audit.py --backup-restore`, with the API and workers stopped for a quiet snapshot. It refuses to seal a snapshot whose audit finds a problem; if so, keep everything and investigate, never force it.
     2. `python scripts/offsite_backup.py seal --snapshot <snapshot> --public-key <founder-public-key> --destination <synchronised-folder>`
     3. `python scripts/offsite_backup.py prune --destination <synchronised-folder> --apply`, which keeps 35 days and always the newest copy.
   - If the copy is made but never arrives off-device, check the synchronisation to the backup provider.
   - Live test: `python scripts/live_test.py stop`, `backup`, `start`, then seal the new snapshot from `.local/live-test/recovery` into the live-test backup folder (never the development one).
3. **Check:** `ops_check.py --offsite <folder>` no longer reports backups.
4. **Record.** Two missed nights in a row: tell the founder, because the 24-hour recovery point is broken.

## Retention job stopped

1. **Notice:** `ops_check.py` reports something already due two days ago.
2. **Fix:** check the daily schedule; run `python scripts/retention_worker.py --check`, then `python scripts/retention_worker.py`. Deletions that hit a hold (an open report, a running job, a live grant) wait by design; they are not failures.
3. **Check:** `python scripts/retention_worker.py --report` shows nothing overdue.
4. **Record.** Late deletion is a privacy matter: note how long it was late.

## Disk full

1. **Notice:** services fail; `df -h` shows a full volume.
2. **Contain:** stop the workers so uploads stop arriving.
3. **Fix:** free space by removing only things that are safe to remove: old system logs (`journalctl --vacuum-time=14d`), old package caches, and old local snapshot folders that already have a checked off-device copy. **Never delete** database files, private media, quarantine files or the newest backups. If nothing safe remains, enlarge the volume (this costs money: ask the founder).
4. **Check:** PostgreSQL starts, `ready` answers, `ops_check.py` exits 0.
5. **Record** and set a disk-space alert below 20% free.

## Suspected data breach

A breach is any unauthorised access to, or loss or change of, personal data: for example someone outside the team reading private photos, a leaked database copy, a stolen staff laptop with a session, or an exposed secret.

1. **Contain at once** (minutes, not hours):
   - **Suspend** any staff account involved (Staff accounts → Suspend → "Security concern"), which ends its sessions.
   - If a server secret leaked, see [Secret exposed](#secret-exposed).
   - If the attacker may have server access: remove their SSH key, change the hosting account password and MFA, and take a disk snapshot for investigation before changing anything else.
   - To sign everyone out at once: `python scripts/end_sessions.py` counts the active signed-in sessions; add `--apply` to end them all in one step (`--scope staff` for staff only). People simply sign in again; accounts and data are unchanged, and each person gets a sign-out-everywhere entry in the audit log. A stolen password still works after this, so also suspend the accounts involved.
2. **Preserve evidence:** keep the API, proxy and system logs, the staff audit history and the suspicious records. Copy logs to an encrypted folder before they rotate. Do not delete anything.
3. **Assess:** what data, whose, how many people, since when, and whether it is still happening. Write it in the incident record.
4. **Notify (founder decision):** Nigerian law (NDPA 2023) is understood to require notifying the Nigeria Data Protection Commission **within 72 hours of becoming aware** of a breach likely to risk people's rights, and telling the affected people where the risk is high. **This must be confirmed in the legal review before the pilot.** The clock starts when the breach is noticed, not when it is understood, so tell the founder at once.
5. **Fix** the cause, then check with the release check and a review of the relevant code.
6. **Record:** the full timeline, what was exposed, who was told and when.

## Secret exposed

| Secret | Rotate by | Side effects |
|---|---|---|
| Database password (application role) | New password for the role (`ALTER ROLE ... PASSWORD` with a SCRAM verifier), update the server's environment file, restart API and workers | None for users |
| Database owner password | Same, then update `DWELLGROUND_MIGRATION_DATABASE_URL` | None |
| Phone code key (`DWELLGROUND_PHONE_OTP_KEY`) | New random value, restart the API | Codes in flight stop working; people request a new one |
| MFA encryption key (`DWELLGROUND_MFA_ENCRYPTION_KEY`) | `python scripts/rotate_mfa_key.py begin` (new key, old one kept as previous), restart, `reencrypt`, `status`, `finish`, restart. `finish` refuses while any secret still needs the old key | None: staff keep their authenticators. If the stored secrets themselves leaked with the key, also reset every staff authenticator |
| Backup private key or passphrase | Make a new key pair on the founder's device (`offsite_backup.py keygen`), put the new public key on the server and take a fresh backup | Old copies stay readable with the old key only; prune them on schedule |
| Hosting, domain, backup or repository account | Change the password and MFA, review the account's access log | None |

Then:

1. Run `python scripts/secret_scan.py`, which checks that no configured secret appears in tracked files or git history.
2. If the secret was in the repository's history, rotating it is the fix. Rewriting history is a destructive step: ask the founder first.
3. **Record** what leaked, where, when it was rotated and whether it was used. If it could have exposed personal data, follow [Suspected data breach](#suspected-data-breach).

## Lost staff device

Follow [Staff operations: Lost or replaced phone](STAFF_OPERATIONS.md#lost-or-replaced-phone). If the device was signed in, also **Suspend** the account until the person has reset their authenticator and password. If the device held server access (an SSH key), remove that key from the server.

## Bad release

1. **Notice:** errors or failed checks right after a release.
2. **Contain:** if users' data could be harmed, stop the API at once.
3. **Fix:** go back to the previous application version (the previous release tag), restart services, run `ops_check.py`.
   - Migrations move forward only and refuse to drop retained history, so there is no database downgrade. If the new release only added schema, the previous code runs against it unchanged. If it damaged data, use [Restore from backup](#restore-from-backup).
4. **Check:** the release check on the fixed commit before releasing again.
5. **Record.**

## Monthly restore drill

On the first working day of each month, using that night's off-device copy:

```
python scripts/offsite_backup.py restore --archive <newest>.dgbk --private-key <key-file>
python scripts/recovery_audit.py --restore-snapshot .local/recovery/restored-<snapshot>-<id>
# a live-test snapshot (decision 169) restores the same way:
python scripts/recovery_audit.py --restore-snapshot .local/live-test/recovery/<snapshot>
```

Without `--keep`, the recovery database is removed after the checks. Record the date, snapshot name, the printed counts and every timing. A failed drill is an incident: the backups cannot be trusted until it passes.

## Open work (known gaps)

- **Switch-over after a restore is manual** (rename databases, re-apply grants, move media). It should become one guarded command once the server exists.
- **Tools refuse the pilot server** until the production-settings delivery: `recovery_audit.py`, `database_roles.py apply` and `ops_check.py` check for the local project cluster.
- **Removing a former privileged administrator** is still a server-operator task without a guarded tool ([Staff operations](STAFF_OPERATIONS.md#handing-over-the-privileged-administrator-duty)).
- **Timings at pilot size are not measured yet** (F31, then the first drill on the pilot server).

## Incident record

Copy this for each incident and keep it with the founder's records, not in the repository if it names people.

```
Incident:            (short title)
Noticed:             (date, time, by whom or which alert)
Personal data:       (none / possibly / yes: what, whose, how many)
Timeline:            (time - action - result, one line each)
Service restored:    (date, time)
Cause:               (what actually went wrong)
Data lost:           (none / what and how much)
People told:         (users, regulator, provider: who, when, by whom)
Follow-up:           (fix, test, runbook change)
```
