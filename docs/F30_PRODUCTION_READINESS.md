# F30 production-readiness preparation

Status: **first eight deliveries locally complete** (decisions 157-166; the seventh and eighth, live-test settings and tools, passed the full release check `20261107T225233Z-372e42e1` on commit `372e42e`: 1271 backend cases, 32 browser journeys; the sixth, session and MFA-key tools, passed the full release check `20261107T195807Z-456a567f`) on 7 November 2026: the first four verified by the full release check (the third and fourth together, on commit `0ca096e`: 1216 backend cases, all 32 browser journeys), the fifth (runbooks and checked restore) by the full release check on commit `f2b097c` (1226 backend cases, 32 browser journeys). This is preparation only. Nothing here buys a service, connects a provider, deploys, opens a public address or collects real data; each of those needs the founder's explicit approval (AGENTS.md stop-and-ask list). Prices below are indicative estimates to be confirmed with real quotes before any purchase.

## What M1 requires (SRS sections 38-40)

- HTTPS, secure HttpOnly cookies, CSRF, rate limits, staff MFA, secret management, restricted evidence access, security logging and dependency maintenance (section 38).
- Approved incident handling and provider arrangements before real personal data (section 39).
- Backups with a recovery point of at most 24 hours, restoration within 8 hours, a recoverable media arrangement, monitoring, failed-job alerts, health checks and tested restoration; 99.5% monthly availability objective during the pilot (section 40). Targets must be measured, not claimed.

## Already in place (locally verified)

- Health endpoints: `/api/v1/health/live` and `/api/v1/health/ready` (database reachable and migrations current).
- Leased, finite-retry background queues with visible failures (photos, documents, visit photos, notices).
- Guarded recovery tool (`scripts/recovery_audit.py --backup-restore`): sealed snapshot of database, media and source, restored into a fresh disposable database and drill directory, with digest checks and recorded scheduled deletions. These snapshots stay on the same laptop, unencrypted; they are not off-device backups.
- Retention job with a count-only report (`scripts/retention_worker.py`).
- `scripts/ops_check.py` (first delivery), described below.
- `scripts/release_check.py` (second delivery): one command for every release check, described under Release process.
- `scripts/offsite_backup.py` (third delivery): encrypted off-device copies of sealed snapshots, described under Backups.

## Operations check (this delivery)

`scripts/ops_check.py` runs against the guarded project database and prints **counts only**, never identifiers, names, addresses, file paths or message text, so its output can go to an alert email or monitoring service. It changes nothing.

| Signal | Raises attention when |
|---|---|
| Database | Not reachable or migrations not current (exit 2: the check could not run) |
| Queue stuck | Work is still leased 15 minutes after its lease ended (no worker running) |
| Queue overdue | Work has been waiting more than 30 minutes after it became available |
| Recent failures | Any job failed in the last 24 hours (older failures stay in the totals) |
| Blocked | Photo or scan work is blocked (for example the scanner is unavailable) |
| Retention | Something was already due under the schedule two days ago (the daily job has stopped) |
| Backup age | The newest sealed snapshot is older than 24 hours, or none exists (skip with `--no-backups`) |
| API | With `--api https://origin`, the readiness endpoint does not answer ready |

Exit codes: 0 all well, 1 attention needed, 2 the check could not run. A scheduler runs it every 5 minutes and sends an alert on exit 1 or 2. `--json` gives machine-readable output.

## Proposed pilot deployment (design; needs approval before provisioning)

The pilot serves two Abuja areas and a small team, so the recommendation favours a simple, private, inexpensive layout that runs the code as it is today, over a larger managed platform.

1. **One small Linux server** in a reputable data centre, close to Nigeria where possible (a European or South African region is acceptable). Disk encryption on, key-only SSH, no root login, firewall allowing only 443 (and 80 redirecting to 443), automatic security updates.
2. **Reverse proxy with automatic HTTPS** (for example Caddy) in front of the Next.js web process and the FastAPI API on loopback. HSTS on. One public origin for web and API so cookies stay same-site.
3. **PostgreSQL** on the same server for the pilot, listening only on a local socket, or a managed database with daily snapshots if the budget allows. The application uses two roles (see least privilege).
4. **Private files** on an encrypted persistent volume, outside the web root, in the same separate folders as today (photo quarantine and derivatives, evidence quarantine and pages, visit photos). Only the API reads them, after its own authorisation checks; the proxy never serves them directly. Object storage is a later scalability step and needs code changes.
5. **Malware scanner** (ClamAV) as a separate local service reachable only from the API host, with scheduled signature updates and no other network access. If it stops, uploads fail closed (already the code's behaviour) and the operations check reports the blocked work.
6. **Workers** as supervised services: media worker and notification worker always running; retention job daily; operations check every 5 minutes; nightly backup.
7. **Email and SMS** through approved providers only after the founder chooses them (F28 local sinks stay until then).

## Free live test path (decision 163, advice)

The founder has no hosting budget yet. For a live test with synthetic or invited test accounts only (never real personal data): first a free Cloudflare Quick Tunnel from this laptop (real HTTPS, no account, domain or card; the address changes on every start and works only while the laptop runs), then, for an always-on server, one Oracle Cloud Always Free virtual machine (needs a card for identity checks; capacity is scarce). Free app platforms that sleep, lack a permanent disk or delete free databases after about 30 days do not suit private photos and evidence. Exposing the app is still a founder decision at the time.

## Secrets and least privilege

- **Secrets:** database password, phone code key, MFA encryption key, and later provider keys. They live in a root-owned environment file readable only by the service account (mode 0600), never in the repository, logs or backups' plain text. The existing secret scan runs on every release.
- **Rotation:** each secret has a written rotation step in [the runbooks](RUNBOOKS.md#secret-exposed) (database password: new role password, restart; phone code key: old codes simply expire; MFA key: `rotate_mfa_key.py`, with no re-enrolment).
- **Database roles (fourth delivery):** a *migration owner* role that only the release step uses (`DWELLGROUND_MIGRATION_DATABASE_URL`, same database as the service), an *application* role with row access but no schema, role, database or migration-version changes, and a *read-only* role for reports. `scripts/database_roles.py sql --database <name>` prints the grants; default privileges cover tables from later migrations. In production the owner is an ordinary, non-superuser role and the application role gets no extra group memberships. The browser journeys already run the API and worker as an application role.
- **People:** only the founder holds the hosting, domain and backup accounts, each with MFA. Staff use the application's own MFA staff accounts and never get server access.

## Backups and off-device restoration

| Item | Proposal |
|---|---|
| Recovery point | Nightly encrypted backup (at most 24 hours of loss) |
| Recovery time | Restore within 8 hours using a written runbook |
| What | Database dump plus every private and public file, with the existing digest manifests |
| Where | A separate storage account at a different provider from the server, so one account compromise or provider failure cannot remove both |
| Encryption | Encrypted before it leaves the server; the key is held by the founder offline (printed or in a password manager), never on the backup storage |
| Rolling period | 35 days (the published retention schedule), then deleted automatically |
| Drill | Monthly restore into a fresh disposable database and folder, with the existing digest checks; results recorded |

**Tooling (third delivery):** `scripts/offsite_backup.py seal` encrypts a sealed snapshot to the founder's public key (X25519, HKDF-SHA256, AES-256-GCM in authenticated 1 MiB chunks). The server holds only the public key, so it can write backups but never read them; `restore` needs the passphrase-protected private key, refuses any altered, cut-off or renamed copy and keeps nothing from a refused attempt; `prune --apply` keeps 35 days and always the newest copy; `ops_check.py --offsite` alerts when the newest copy is missing or older than 24 hours. To restore, `restore` decrypts the copy and `recovery_audit.py --restore-snapshot` (fifth delivery) restores and checks its database and media in fresh copies, with timings. Nightly in the pilot: `recovery_audit.py --backup-restore`, then `seal` into a folder synchronised to the backup provider, then `prune --apply`. Founder steps before real use: choose the backup provider, run `keygen` on the founder's own device (not the server) and keep the private key and passphrase in two safe places; a lost key means those backups cannot be restored.

Privacy rule for restores: files deleted under the retention schedule are recorded in `media_erasures`. After any restore, the retention job runs before the service reopens, so its sweep removes any restored file whose deletion was already recorded. Data erased in production leaves the backups within 35 days.

## Incident runbooks (summary; full steps in [RUNBOOKS.md](RUNBOOKS.md))

| Incident | First steps |
|---|---|
| Site down | Check `/health/live` and `/health/ready`; restart the failed service; if the database is down, see below |
| Database unreachable | Check disk space and the database service; restore from the latest backup only if the data is damaged |
| Stuck or failed jobs | Run `ops_check.py`; restart the worker; failed notices can be retried by an MFA administrator (F28) |
| Scanner down | Uploads stay blocked by design; restart the scanner and update signatures; blocked work resumes |
| Suspected data breach | Contain (revoke sessions, rotate secrets, block access), preserve logs, record what and when. Nigerian law (NDPA 2023) is understood to require notifying the Nigeria Data Protection Commission within 72 hours of becoming aware of a breach likely to risk people's rights, and telling the affected people where the risk is high; **this must be confirmed in the legal review** |
| Lost staff device | Administrator revokes the staff sessions and resets their MFA (F28) |
| Secret exposed | Rotate the secret, revoke sessions if the MFA or phone key was exposed, run the secret scan, record it |
| Bad release | Return to the previous application version; migrations only move forward and refuse to drop retained history, so database rollback is by restore, not downgrade |

## Release process

1. All checks pass on the release commit through `scripts/release_check.py`: preflight, Ruff, secret scan, frontend lint/types/build, the full backend suite in resumable groups, all browser journeys and the count-only reports. The migration drift check and backup-restore drill still run separately before a release. Its first full run passed 1180 backend cases and 32 journeys in about 3 hours 45 minutes.
2. The commit is on `main` of the private repository and tagged.
3. Release steps: backup, apply migrations with the migration role, restart services, run the operations check and the health endpoints, watch for 30 minutes.
4. **Automatic CI** (for example GitHub Actions on the private repository) would run the same checks on every push. GitHub's free plan includes a limited monthly allowance of private-repository minutes; the full suite takes about 2-3 hours, so it would use the allowance quickly. No workflow file is added yet, because pushing one would switch it on; this needs the founder's choice first.

## Indicative monthly cost (to confirm with quotes)

| Item | Estimate |
|---|---|
| Server (2 vCPU, 4 GB memory, 80 GB disk) | about US$12-25 |
| Off-device encrypted backup storage (under 100 GB) | about US$1-5 |
| Domain name | about US$10-20 a year |
| Uptime monitoring and alert email | free tiers exist for this size |
| Transactional email | free tiers usually cover pilot volume |
| SMS codes in Nigeria | per message; needs a provider quote |
| Managed database instead of local PostgreSQL (optional) | about US$15-30 more |

Roughly US$15-35 a month before SMS, which would be the founder's first paid commitment and needs approval.

## Planned F30 deliveries

1. **Done:** operations check and this readiness design (decision 157).
2. **Done:** tracked release check replacing the untracked helper scripts (decision 158).
3. **Done:** encrypted off-device backup tooling, tested with a stand-in destination folder (decision 159).
4. **Done:** separate database roles (decision 160).
5. **Done:** [incident runbooks](RUNBOOKS.md) with the restore time budget, `recovery_audit.py --restore-snapshot`, and the [load-test plan](LOAD_TEST_PLAN.md) for section 40 (measured in F31) (decision 161).
6. **Done:** sign everyone out (`end_sessions.py`) and change the MFA key without re-enrolment (`rotate_mfa_key.py`) (decision 162).
7. **Done:** a `live_test` settings profile that refuses to start without secure cookies, public HTTPS origins, the separate live-test database as the application role, both keys, sign-up off and API reference pages off, plus the Cloudflare visitor-address header (decision 165).
8. **Done:** `scripts/live_test.py`: the separate live-test database and role, its settings file, the public address, a start check, invited tester accounts and resets, and staff invitations (decision 166).
9. **Done:** `live_test.py start | stop | status` runs the API, web app and workers with the live-test settings on 127.0.0.1 only (decision 168); full release check `20261108T113111Z-663e11e2` passed (1278 backend cases, 32 browser journeys).
10. **Done:** `live_test.py backup` and `recovery_audit.py --live-test` take checked, sealed live-test snapshots in `.local/live-test/recovery/` (decision 169); full release check `20261108T143631Z-9b370a82` passed (1285 backend cases, 32 browser journeys).
11. **Done:** `offsite_backup.py` copies and restores live-test snapshots; `ops_check.py --live-test` and `live_test.py health` check the live test (decision 170); full release check `20261108T173430Z-a56d10ef` passed (1292 backend cases, 32 browser journeys).
12. **Done:** [the founder checklist for the free live test](LIVE_TEST_CHECKLIST.md).
13. **Founder decision:** the first real Quick Tunnel test. Starting a tunnel stays the founder's decision. A full `production` profile (real email/SMS provider and a configured scanner) waits for the founder's provider choices.

## Founder decisions needed later (not now)

Hosting provider and region, monthly budget, domain name, email and SMS providers, off-device backup provider, whether to turn on CI minutes, and the legal review of breach notification and the retention periods.
