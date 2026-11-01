# F01–F09 integrity review and F10 completion evidence

26 October 2026 (Africa/Lagos). Authorized by the founder's request to investigate effects of network/power interruption, fix findings, add password eye controls and continue the next scoped SRS batch.

## Result and scope

No current database corruption or checked application-security regression was found. Two recovery weaknesses and the frontend dependency/lock installation issues below were corrected. Evidence covers the current local prototype and available project logs; it cannot establish that no historical compromise ever occurred. No production system, another project, real customer data or existing PostgreSQL service was accessed or changed.

## Findings and corrections

| Finding | Correction / evidence |
|---|---|
| Direct `.env` writes could truncate working configuration during interruption | Exclusive temporary file, flush/fsync and atomic replacement; failure tests preserve original bytes; missing/truncated credentials are never silently regenerated for an existing cluster |
| Upload cleanup could delete a committed original when commit acknowledgement was lost | Preserve files after a commit is attempted; a simulated committed transaction followed by a lost acknowledgement returns 503, then the same retry key retrieves the original record/file without duplication |
| The same ambiguity can affect generated derivatives | Worker preserves potentially committed derivatives; regression proves the ready derivative remains available and no second job is claimed |
| Incomplete/extraneous optional frontend packages and stale lint peer declarations | Complete the lock with project-local npm 11.21.1; clean install succeeds, final npm inventory has no problems. Three narrow plugin overrides retain documented Next/ESLint 10 compatibility. No global tool replacement, blanket legacy-peer-deps or disabled lint checks |
| Installed antivirus was unavailable | No protection settings changed. Application scanner defaults to unconfigured; missing/unavailable/error/rejected scans cannot produce a ready preview. Test emulation is confined to guarded synthetic tooling |

## Database, file and recovery evidence

- Verified cluster identity and workspace data directory, loopback `127.0.0.1:15432`, explicit current migrations and known schema. Durability settings `fsync`, `full_page_writes`, `synchronous_commit` and data checksums are enabled.
- Offline checksum exercise: **2,114 files / 6,662 blocks**, **zero bad checksums**. Only the project-owned cluster was cleanly stopped/restarted. Original heap/index checks with `pg_amcheck`, including parent/root/heap consistency checks, passed. Temporary amcheck extension removed if created by the audit.
- Zero invalid indexes/unvalidated constraints or checked lifecycle inconsistencies: no closed-owner active drafts, unarchived offers under archived properties, selected photos under archived properties, unrevoked disabled-account sessions or non-Argon2 password records in the audited development dataset.
- PostgreSQL authentication uses SCRAM-SHA-256, with zero trust/plaintext-password rules and zero invalid authentication rules. No restore databases remained after cleanup.
- Available project log: **one interrupted-shutdown event and one automatic-recovery message**, zero PANIC entries and zero matched corrupt-page/checksum messages. These counts concern only this project's available log.
- Baseline snapshot: **151 source files**, configuration and database dump; restored **21 tables / 13 rows**, identical row fingerprints.
- Final F10 code snapshot: **162 source files**, configuration and database dump; restored **22 tables / 13 rows**, identical row fingerprints. Each restore used a newly created random project recovery database; no existing database was overwritten. Development records and credentials were preserved.
- Current development dataset contains **zero original photo records and zero derivative records**. No missing/changed/orphan files were found in its configured media directories. Media behavior is additionally exercised with synthetic files in isolated tests; this is not a claim that real customer photos were scanned.

Snapshots are ignored under `.local/recovery/`. They contain private configuration/database content and must never be committed or shared. They provide local source/config/database recovery; managed media backups, encrypted off-device copies, approved retention and a production recovery arrangement remain operating work.

## Code, dependencies and verification

| Check | Final result |
|---|---|
| Complete backend regression, including F01–F10 | **327 passed**, zero skipped/warnings, **631.74s (10:31)** |
| New F10 regression cases | **43** new recovery/protocol/conversion/queue/authorization cases included in that complete run |
| Focused checks | 26 validation/API cases passed in 12.01s; 39 photo/media integration cases in 186.87s; four additional interruption/retention/timeout cases in 19.37s |
| Complete browser workflows | **16 passed** in **1.9 minutes**, installed headless Edge with temporary profile, no retries |
| Password behavior | Keyboard show/hide, no accidental submission, preserved values/autocomplete, blur hiding, independent reset/confirmation, actual registration/login/reset, all existing staff/reauthentication forms |
| Media browser behavior | Actual synthetic processed private preview, content validation, lost upload response/retry, no duplicate, unauthorized preview denial, removal/archive and 360 px layout |
| Ruff check / formatting | Passed; **98 Python files** formatted |
| Frontend lint / build / types | Passed on final code and repaired dependency installation |
| Python dependency integrity | **44 pinned packages** match installed versions; `pip check` passed |
| Known-vulnerability advisory checks | Python lock and complete frontend dependency audit report no known vulnerabilities; no claim about undisclosed vulnerabilities or all OS/runtime binaries |
| Reproducible frontend dependency check | Pinned local npm clean install and complete inventory passed with no missing/invalid/extraneous packages |
| Migrations / CLI guards | Development upgrade/drift, guarded staff and media worker checks passed; no staff account created |
| Final runtime smoke | Passed: **34 API paths / 37 operations**, page shells, actual database readiness/forwarding and anonymous denial |

The first browser run passed fourteen journeys and stopped two staff journeys because a partial label selector matched both the activation-token input and its new eye button. Exact selectors corrected that ambiguity; all sixteen passed in the final run. Initial style findings were fixed. A Windows EBUSY interrupted the first dependency reinstall; retries and corrected local tooling completed the install. An automatic approval-review timeout prevented one lock command from starting; its permitted retry succeeded. These failed/incomplete attempts are not counted as passing checks. Browser output retains the existing harmless NO_COLOR/FORCE_COLOR warning; the newer package manager reports a native resolver install-script policy notice. No blanket script-policy bypass was enabled; final lint/build/browser checks passed.

## F10 capability and remaining boundaries

The password eye controls and durable media foundation are implemented. Transactional jobs, leases/reclaim, finite retry/backoff, stale-worker rejection, exact-byte scanner protocol, timed metadata-stripping conversion, versioned retry and authorized private derivatives are tested. Removal/archive/closure invalidate work; retained original/derivative bytes count toward limits. Original files, staff/public file access, scan overrides and property publication remain unavailable.

The normal app has **no working real scanner configured**, so new uploads remain blocked and cannot obtain previews. Actual project-owned scanner provisioning/signature maintenance, production decoder isolation, managed storage/alerts/recovery and approved privacy/retention are prerequisites for real use. The separate conversion process is not an OS sandbox. Publication/review, public search, payments, real email/SMS and deployment were not built. Stop at F10 and require a new founder instruction for another batch.
