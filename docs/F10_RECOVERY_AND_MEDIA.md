# F10 — recovery audit, password visibility and durable private media

Authorized by the founder's request to audit F01–F09 for network/power interruption effects, fix findings, add password show/hide controls and continue the next SRS stage. This advances media handling (SRS sections 37–38 and sequence step 4); it does not authorize review/publication, real customer data or deployment.

## Audit and recovery scope

Preserve a local source/configuration/database snapshot before changes. Verify project-owned PostgreSQL identity, durability settings, migration state, relational invariants, physical checksums where supported, backup restoration and photo/file consistency. Do not modify existing records to invent a clean audit result. Review authentication/authorization and dependencies; run complete backend/browser regressions and final build/lint/type checks. Reports contain counts/status only, never credentials or private record contents. Evidence cannot establish that no historical compromise ever occurred.

A restore exercise creates a fresh `dwellground_recovery_<random hex>` database only on the verified project cluster; it never overwrites a pre-existing database. Verify restored schema/row fingerprints against the quiescent development snapshot, then remove only that newly created database. Local backups remain ignored and private; same-disk backups do not protect against disk/laptop loss.

The dependency inventory found incomplete/extraneous optional frontend packages and stale ESLint peer declarations. Keep maintained ESLint 10.13.0 with Next 16.4.3: the [Next.js documentation](https://nextjs.org/docs/app/api-reference/config/eslint) explicitly supports ESLint 10 and identifies the stale plugin declarations. Three narrowly scoped npm overrides align those plugins' ESLint dependency with the direct pin; do not enable blanket legacy-peer-deps or disable checks. Rebuild the dependency tree from the resulting lock, verify npm inventory, rerun lint/build/types/browser checks and dependency advisories. ESLint 9 is not the final solution because its [upstream maintenance has ended](https://eslint.org/version-support/).

The existing npm 11.6.2 also generated incomplete optional lock entries and false invalid-version diagnostics. The project now pins **npm 11.21.1**, installed only under ignored `.cache/npm-tool/`; its published engine range supports the existing Node runtime. Regenerating the lock and running clean install/inventory with that tool resolved missing/extraneous/invalid packages. System Node/npm and other projects were not changed. See README bootstrap commands; regular npm run scripts do not require a global tool upgrade.

## Interruption fixes and password controls

The initial review found direct, truncating `.env` writes in the database helper. Replace with a flushed, fsynced temporary file and atomic replacement; preserve credentials, retain an existing file on failure and never overwrite a surviving configuration with invented secrets. Test failures/restarts. Existing local mail/SMS already use atomic delivery; unusable messages after failed transactions remain documented.

The audit also identified upload cleanup after an ambiguous commit acknowledgement: the database may have committed even though the client observes an error. Preserve the file once commit is attempted, then let an idempotent retry/audit reconcile the result. Test a real committed transaction followed by a simulated lost acknowledgement. Apply the same rule to worker derivatives; keep uncertain files inaccessible rather than deleting potentially committed content.

Use one accessible password input with an eye button across account creation/login, reset/confirmation, phone reauthentication, staff password, closure and landlord activation. Hidden by default, type=button, clear Show/Hide label and pressed state, keyboard focus, no persistence or change to password values/autocomplete. Reveal applies only to that field and is reset on hiding/leaving the page. Activation tokens may use the same secure-field control with their own label.

## F10 media scope

- Transactionally enqueue one durable job for a selected photo, including existing quarantined selections. PostgreSQL leases, bounded attempts/backoff, expiry/reclaim after interruption, terminal failures and explicit owner retry. Claim/recovery must not lose work or allow stale workers to overwrite newer results.
- Scanner integration defaults to **unconfigured**. Implement an explicit loopback ClamAV INSTREAM adapter for a separately configured project-owned scanner. Do not connect to an arbitrary existing service, enable antivirus, alter laptop protection settings or equate image validation with scanning. Provider failure, timeout, malformed response and missing source fail closed.
- Only a successful scan of the exact stored digest permits bounded image conversion. Perform conversion in a separate timed process, remove metadata via a new image canvas, produce a private bounded derivative and verify its digest/size before committing results. Original files are never served.
- Owner-only, no-store authorized derivative access, current account/property/photo/job state checked each time. No staff/public access and no publication eligibility. Removal/archive/closure cancels jobs and invalidates in-flight results transactionally. Non-active owners cannot acquire previews.
- Basic private processing status, useful failure text, retry and a preview only when the backend allows it. No payment, reviewer approval or claimed ownership verification is conferred.
- Synthetic scanner emulation exists exclusively in guarded test tooling and test databases; it is never selectable as an application scanner/provider. Tests may prove the pipeline without claiming actual malware scanning. The laptop's installed Defender reported unavailable; real local scanning remains an explicit operational prerequisite.

## Deferred operating work

Real scanner provisioning/signature maintenance, managed object storage, real evidence/staff review, production worker hosting/alerts, approved retention/erasure and off-device encrypted backups remain later arrangements. Orphan files must be detected and kept inaccessible; do not silently delete originals or manually mark them clean. Full media/publication readiness cannot be inferred from this prototype batch.
