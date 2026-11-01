# F20 second delivery — private document quarantine

**Implemented and verified, 29 October 2026:** 108 distinct targeted backend checks across two successful runs, all 30 browser journeys, migration/drift, code/frontend checks, nonempty evidence/photo/history recovery, development snapshot/offline compatibility and normal preview restoration passed. The entire backend suite was not rerun. [Actual results and retained failed-run evidence](progress_tracker.md).

The founder's continuation after the verified first F20 delivery authorizes this bounded local software work. It implements owner document intake/validation, retained quarantine metadata/history and recovery using synthetic fixtures. **F20 remains in progress:** document scanning/safe derivatives and dedicated short-lived staff photo/evidence access are still required. F21 does not start and the M1 endpoint remains F32.

## Operating boundary

Normal document intake and all staff/original file access remain disabled. Only the explicit synthetic test harness can exercise intake: test environment, the guarded `dwellground_auth_test` database on this project's loopback port 15432, exact current schema/cluster and fictional example-domain owner. No configuration flag can enable this in development. Existing policy metadata is necessary for a test intake but cannot activate real collection. No new evidence-reader permission or download route is added.

## Intake contract

- Active ordinary owners of their own private draft can supply identity or property-specific letting-authority fixtures. Field-visit evidence and existing property photos use separate later/existing workflows. No actual identity-document types, lawful basis or retention schedule is selected for the operator.
- Raw binary input, session CSRF, allowed Origin, durable quota, two in-process intake slots, a 30-second stream deadline and a 10 MiB actual-byte ceiling. Authorization/gates precede body reads and are rechecked after streaming/validation. Owner/context/policy changes during intake fail closed.
- Validate JPEG/PNG/WebP using the existing bounded image inspection and PDF using pinned pypdf strict parsing in a separate child process. PDF admission rejects encryption, malformed structures and more than 20 pages. Validation is not antivirus scanning, PDF sanitization, proof of identity/authority or OS sandboxing. Children have a restricted environment, bounded input/output and a hard timeout; production resource/isolation arrangements remain unapproved and no real intake is enabled.
- UUID-only private files in a separate ignored quarantine directory. Never retain supplied filenames or document contents in audit/metadata responses. Every document stays unscanned and unreadable through the API. No preview link, raw original, staff bypass or fake clean result.
- Bind each intake to exact current owner-review content context and evidence-policy revision, including a capture before body read and a final recheck. Reusing a request UUID with different purpose/bytes/context conflicts. Idempotent retry never restores a removed/withdrawn document. Policy/content replacement cannot revive an old binding.
- Prototype bounds: two selected documents per purpose, twenty retained per property, 40 MiB retained per owner, 128 MiB and 256 physical files across the evidence directory, including crash orphans. These are local engineering limits, not an approved deletion policy. Removed/withdrawn documents and original files continue to count. File writes are exclusive and fsynced. Uncertain database commits preserve possibly committed files for audit/retry.
- Owner removal and property archive/account closure retain versioned withdrawal history transactionally. Reads enforce current policy/time/context; current binding is never a completed check. Suspension blocks access. Future erasure must preserve invalidation/history needed to prevent revival.
- Recovery captures/restores evidence originals and orphans beside existing photo media only into a fresh drill directory and a fresh guarded disposable database. Preserve old snapshot verification and refuse missing/changed/unsafe media or malformed evidence history.

## Verification and stop

Test anonymous/other-owner/staff denial, development-gate refusal before streaming, strict test-environment/cluster guards, content/stream/deadline bounds, duplicate retries, stale/replaced/expired policy and content, mutation during validation, quotas including retained/orphan bytes, interrupted/ambiguous writes, withdrawal/archive/closure and nonempty restoration. Browser exercises only the synthetic harness; the normal preview stays blocked. Record actual checks, retained failures and remaining F20 requirements in the tracker, then restore the normal preview and stop.

Parser references: [pypdf 6.21.2 release](https://github.com/py-pdf/pypdf/releases/tag/6.21.2) and [PdfReader strict parsing](https://pypdf.readthedocs.io/en/latest/modules/PdfReader.html). A parser result does not establish that untrusted documents are safe to view.

The subsequent founder continuation authorizes [the third F20 document-scanning delivery](F20_DOCUMENT_SCANNING.md). Its checks are tracked separately. Normal collection/file access and actual scanner activation remain unavailable; safe document derivatives and dedicated temporary staff access still prevent full F20 completion.

The founder continued with [the fourth F20 private document-derivative delivery](F20_DOCUMENT_DERIVATIVES.md). It is verified with generated fixtures; actual results are tracked separately. Real intake/all evidence readers remain disabled, the scanner unconfigured and short-lived staff photo/evidence access still unfinished. No F21 or endpoint change.

The [fifth temporary staff-access delivery](F20_TEMPORARY_STAFF_ACCESS.md) is verified and closes the present F20 local software scope. Earlier incomplete/stop statements describe their historical deliveries. Real operating approvals, collection/readers and scanner/providers remain disabled; F21 has not started and F32 remains the endpoint. See the tracker for actual evidence.
