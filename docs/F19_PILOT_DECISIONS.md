# F19 - local pilot operating-decision controls

Authorized 29 October 2026 by the founder's repeated continuation after the concrete F19 implementation question. Scope is the reviewed [implementation contract](F19_IMPLEMENTATION_CONTRACT.md), developed and tested with synthetic data. See the progress tracker for actual verification status; this scope document alone does not establish completion or operating approval.

**Local software status: complete and verified; stopped at F19.** Final application code had 638 full-run backend passes; the sole API-inventory expectation failure was corrected and all six health/API checks passed. All 639 backend cases are covered successfully across those runs, not a single 639-pass run. The final 29 browser journeys, migration/drift, database/media restoration, offline integrity and normal preview checks passed. Actual operating approval remains absent; the normal registry is empty. The tracker retains exact run boundaries and failed/interrupted evidence.

## Implemented contract

- A dedicated `pilot:manage` capability belongs only to a sole-role privileged administrator using the existing current staff session/MFA checks. Ordinary administrators, verifiers, owners, founder-private and mixed-role accounts do not inherit it. No public registration, staff provisioning or evidence-access permission changes.
- The normal registry begins empty. Migration `0019_pilot_decisions` creates a singleton head and retained revisions without seeding real or synthetic coverage. Dawaki/Gwarinpa are the chosen planning pair, not actual approved catalog/database entries.
- Each save requires the current expected revision. Revisions retain predecessor, actor/time, structured area references, bounded policy/coverage/privacy/responsibility codes, categories, localities choice, explicit approval acknowledgements, dates and review-age limits. Unknown remains distinct from refusal/zero. No raw documents, exact addresses or contact/identity values belong in these metadata fields.
- Approved decisions need two distinct neighborhood entries in the explicitly selected structured region, supported property/information categories, all four procedure references and both confirmations. Region labels alone are not authoritative evidence that a place is in FCT; the referenced operating boundary decision must establish it. Outside-FCT expansion is not inferred.
- An existing approved operating decision may be recorded as the first complete revision or as a replacement. An obligatory empty draft would add no independent review, so direct first recording uses exactly the same completeness, role and audit checks as replacement. No actual operating decision is supplied by this batch.
- Draft, approved and withdrawn are recorded states; unknown, scheduled and expired are calculated where applicable. Effective-from is inclusive; valid-until is exclusive. Approved saves require an unexpired deadline checked after awaited validation. Reads never renew. Withdrawal needs a structured capacity/policy/coverage reason. Every accepted save, including identical/reverted values, creates a new revision.
- `include_localities` is explicit and false by default. Without it, estates/localities are not automatically covered by their neighborhood. A selected node must be an actual covered neighborhood or an explicitly included child locality; the unit's property type must also be supported.
- A decision revision supplies coverage readiness only. It does not complete identity, authority, visits, photo/detail review, contact verification or final listing approval. All publication responses remain false; preliminary submission requirements retain their existing meaning.

## Integrity, concurrency and privacy

Writers use one database-local transaction advisory lock; registry reads use its shared counterpart. Existing identity/property locks precede registry reads. A registry writer locks only its own authenticated identity and the registry, never owners/properties or assigned verifiers. This serializes first writes/replacements and protects a review action's decision revision until transaction completion without reversing the existing owner/verifier lock order.

The current head references retained revision history. PostgreSQL constraints explicitly require a non-null predecessor for every later revision, a first area when a second is recorded, and a region when an area is recorded; NULL cannot satisfy these dependency checks. Service reads independently validate those structural requirements. Each record includes a deterministic digest binding predecessor digest, fields, actor and timestamp. This is an integrity check, not a secret signature or proof against an actor able to rewrite the entire database. Reads reject a missing/rewound head, missing predecessor, malformed current record or digest mismatch. Recovery checks the complete retained chain, schemas and place relationships. A nonempty downgrade refuses to erase decisions. Future erasure must retain the head/invalidation and justified minimal history; it cannot reset the registry to revision zero.

The owner review digest now includes the global pilot revision. Deploying this context format can make previously submitted contexts stale; it does not rewrite their retained events. Changing/reverting a pilot decision cannot revive an old request. Rejection remains handled until explicit owner resubmission; corrections and assignments retain their original contexts/history. Reads of coverage are evaluated against current server time even when the worker is stopped. Future publication/contact/viewing implementations must independently recheck every applicable decision/check and deadline rather than treating this readiness result as approval.

Staff history remains paginated. Owner coverage feedback contains only its decision revision, supported/reason/time/deadline and `publication_eligible: false`; procedure references, actor identity, other areas/owners and evidence are excluded. Existing F15/F18 triage allowlists are unchanged.

## Screens and endpoints

| Interface | Purpose |
|---|---|
| Account security -> Pilot operating decisions | Restricted staff metadata screen with a structured catalog picker, explicit categories and replacement/withdrawal controls |
| Owner Review checklist -> Approved pilot coverage | Backend-calculated coverage readiness, alongside the remaining independent checks |
| GET/POST `/api/v1/auth/pilot` | Restricted current decision and expected-version recording |
| GET `/api/v1/auth/pilot/history?page=1` | Restricted retained history, 20 per page |
| GET `/api/v1/landlord/properties/{id}/coverage` | Own-property safe coverage feedback |

Staff dates are entered/displayed in Abuja time; persistence uses aware timestamps/UTC. Private screens remain no-store and memory-only. They clear on page hide/visibility changes, reload authorization on focus/restored navigation, and require explicit reload after uncertain writes. No offline retry queue or browser persistence is added. A successful server commit followed by a lost response must be inspected through reload, not silently replayed.

## Recovery and limits

The recovery auditor now includes `pilot_history_mismatch`; a finding prevents a snapshot success marker. The restored disposable database's pilot chain is checked as well as exact row fingerprints and existing media references. Synthetic restoration retains nonempty decision history alongside the earlier corrected/rejected review and cancelled assignment history, processed/removed photos and an orphan. Normal development recovery remains a fresh guarded disposable database and a fresh ignored media drill folder; live rows/files are not overwritten.

Operating metadata is not an approved verification procedure. Actual boundaries/categories, responsible reviewers, accepted evidence, lawful processing/retention, real scanners/providers and production support remain operating work. No evidence intake/access, completed findings, publication, public search, real delivery, infrastructure purchase or deployment is added. Stop after actual checks/reporting and normal loopback preview restoration; F20 is not authorized by this batch.
