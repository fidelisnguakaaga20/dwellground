# F09 — private property photo intake and quarantine

Authorized 26 October 2026 by the founder's subsequent “CONTINUE NEXT BASE ON SRS”. This advances SRS section 43 step 4 (properties → charges → media), scoped to one capability: safe local photo intake. F01–F08 remain completed history.

## Scope and safety boundary

- Owner-only upload/list/remove screens and APIs for synthetic property photos. Ordinary active landlords only; staff have no ownership bypass. Archived properties are read-only. Account closure withdraws the associated photo records transactionally.
- JPEG, PNG and WebP validated from content using Pillow, never filename or declared image type. Maximum 10 MiB compressed, 24 million pixels, 12,000 pixels per dimension, single frame only. Full decode follows structural verification. These are prototype resource bounds, not guarantees of malware safety.
- Twelve current photos per property (one current rental offer per property). Removed/withdrawn records and originals remain private pending an approved retention procedure. Additional prototype safeguards: 24 lifetime uploads per property, 240 MiB retained bytes per owner, twelve upload attempts per owner per fifteen minutes and two concurrent intake requests per API process. Removed files continue to count toward retention quotas.
- Upload uses a raw bounded binary request, an explicit UUID retry key in the path, exact Origin and session CSRF protection. JSON routes retain their existing 16 KiB bound. Authorization/quota checks precede reading upload bytes, then current account/ownership/state are rechecked before persistence. No URL fetching, multipart parsing or client-selected storage paths.
- Local quarantine files live exclusively under an ignored workspace directory outside frontend/public. UUID filenames only; client filenames, MIME claims and EXIF are never copied into database metadata, events or responses. No download/static route, signed URL, thumbnail, staff file access or public derivative is provided.
- Idempotent retry returns the original record for identical property/key/content. Key reuse with different content conflicts; removed records cannot be resurrected. Owner and property locks serialize capacity checks and changes. Minimal action/version events omit uploaded content and names.
- Failed transaction/storage writes clean up files created by that request. A process/host crash can leave inaccessible orphan quarantine files; automated orphan reconciliation and durable processing jobs are follow-up work. This is a local synthetic prototype, not a production storage adapter.

## Deferred media requirements

Pillow validation is **not malware scanning**. All accepted files remain `quarantined`, never `clean`, verified or publishable. Real scanning, isolated durable workers/retries, metadata-stripped derivatives, staff review/access rules, object storage and retention/orphan cleanup need a separate batch. Publication must remain unavailable until those requirements and the rest of SRS section 15 are satisfied. Originals may contain location metadata; they must never be served. No real identity evidence or customer/property data is authorized.

## Validation plan

Real guarded PostgreSQL migration round trip/drift, owner/role/lifecycle isolation, actual streamed oversize input, invalid/truncated/spoofed/animated/oversized images, retry conflicts, concurrent limits, quota persistence, rollback/file cleanup, no download/public exposure and browser upload/removal at 360 px. Re-run relevant existing security/account/property regressions, lint, types, build and runtime checks. Record actual results in the tracker.

Pillow API behavior reviewed against its [Image reference](https://pillow.readthedocs.io/en/stable/reference/Image.html); use the pinned dependency version in the lock file. Validation and quarantine do not replace the SRS scan requirement.

F10 recovery correction: cleanup is safe for failures before a commit is attempted. If commit acknowledgement is lost, keep the newly created original, because the database may already have committed its record. An inaccessible orphan is preferable to deleting a possibly committed file. F10 adds a regression for this case and explicit audit/recovery evidence; the historical F09 test results do not imply this case was covered then.
