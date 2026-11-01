# F11 — local media-inclusive recovery

Authorized by the founder's subsequent “CONTINUE NEXT BASE ON SRS” on 26 October 2026. This finishes a bounded recovery part of media handling (SRS sections 38, 40–41 and sequence step 4).

## Scope and safety

- Extend the existing guarded local source/configuration/PostgreSQL snapshot with original and derivative bytes, a strict UUID-only media manifest and file hashes. Include retained removed/withdrawn files and inaccessible orphan files; do not erase, repair or grant access to them.
- Stop the development API/worker/web first. Hold PostgreSQL SHARE table locks and export one repeatable-read snapshot to `pg_dump`, so row fingerprints and media references use exactly the same database view. Recheck media inventory after capture and the restore exercise. Any missing, changed, unexpected, linked or excessive file fails the snapshot; incomplete snapshots have no completion marker. An orphan with a canonical UUID filename, including an empty crash fragment, is preserved as unreferenced, never promoted to a photo record.
- Restore the PostgreSQL dump only into the existing freshly created, identity-guarded disposable database. Restore media only into a fresh ignored recovery-drill directory, never development storage or a web root. Match restored media references against restored database records. No API or worker runs against the restored database/files.
- A final atomic completion catalog hashes all required artifacts. A separate offline verification command detects missing/changed artifacts and safely rehearses media extraction. Reject traversal, duplicate entries, symlinks, unexpected members, compression and excessive counts/sizes. Hashes detect accidental corruption; they are not signatures or proof against an attacker who can replace the entire snapshot.
- Use synthetic fixtures and real project-owned PostgreSQL for tests. No migrations, application endpoints, account changes, real scanner activation, provider purchase, real data, publication or deployment.

## Operating limits

This is a manual, same-laptop prototype recovery procedure, not encrypted off-device backup, approved retention, disaster recovery automation or a production RPO/RTO guarantee. Snapshots contain private configuration, database data and original images (possibly location metadata). Keep them ignored/private and never share them. Recovery drill copies are equally private and retained locally for inspection; no automatic erasure policy is invented.

Real scanner/signature maintenance, production decoder isolation, managed storage, off-device encrypted backups, monitoring/alerts and retention decisions remain operating prerequisites. Restoring bytes never changes a photo's processing, moderation, availability or access state.

Prototype limits: 10,000 media files, 1 GiB total media bytes, existing 10 MiB originals/2 MiB derivatives, bounded JSON and ZIP central directories, and 2 GiB combined snapshot artifacts. Media archives use stored entries, no compression, ZIP64, comments, links or nested user-selected paths. A catalog proves artifact integrity only. `--verify-snapshot` is offline artifact/media verification and does not claim a fresh database restore; the capture command performs the actual database/media restoration exercise. F10 snapshots lack the new catalog/media archive and remain historical database/source backups.

PostgreSQL snapshot synchronization follows the official [`pg_dump --snapshot` documentation](https://www.postgresql.org/docs/current/app-pgdump.html) and [snapshot synchronization functions](https://www.postgresql.org/docs/current/functions-admin.html#FUNCTIONS-SNAPSHOT-SYNCHRONIZATION).

Stop after F11 checks and report evidence. Another batch needs a new founder instruction.
