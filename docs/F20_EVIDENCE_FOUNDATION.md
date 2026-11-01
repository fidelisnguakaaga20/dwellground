# F20 private evidence foundation — first delivery verified

The founder's continuation after F19 authorizes the next bounded local implementation. This first F20 delivery covers the evidence-access/retention contract and its fail-closed status, using synthetic decisions. It is implemented and verified on 29 October 2026: 76 focused backend checks, all 30 browser journeys, migration/drift, code/frontend checks, nonempty synthetic restoration, development/offline recovery and normal preview restoration passed. The entire backend suite was not rerun for this delivery. See [actual results and retained failures](progress_tracker.md). **F20 as a whole is not complete.** The M1 endpoint remains F32; no extra batch number or reduced acceptance criterion is introduced.

## Why this delivery is bounded

SRS sections 15, 38 and 39 require an approved verification procedure, responsible reviewers, lawful processing arrangements and category-specific access/retention rules before real collection. These operating choices remain open. Recording metadata about a procedure cannot substitute for that procedure, and F19 pilot metadata cannot grant document access. Do not invent identity-document types, legal bases, retention periods or approved staff on the founder's behalf.

## This delivery

- Add a dedicated `evidence_policy:manage` permission for a sole-role privileged administrator with current MFA. Other staff and mixed roles do not inherit it. It is a metadata permission, never permission to read evidence.
- Store append-only policy revisions with optimistic concurrency, a serialized singleton head and a complete digest-linked history. Unknown values stay unknown. Empty history is valid; orphaned, malformed or changed history fails closed. Retained history cannot be downgraded away.
- Draft, recorded, scheduled, expired and withdrawn metadata remain distinct. A recorded decision requires bounded internal references to existing processing, verification, access, retention and incident procedures; four separate retention categories; explicit reviewer-role choices; and dated confirmation. All local examples must be synthetic.
- Raw identity evidence, property-specific authority evidence, visit evidence and property-photo review have distinct rules. Retention is measured from collection; outcome retention from a later minimal outcome record. These are proposed contract fields, not a running deletion/retention service or actual legal approval. No raw BVN/NIN collection is introduced.
- Expose restricted policy/history screens and safe own-property status, excluding internal references, retention values, staff identities, private addresses and contact values from owner responses. Every response explicitly keeps document intake and staff file viewing disabled, including when synthetic policy metadata is current. Existing owner-only photo previews keep their existing guards.
- Preserve local-only/network-only PWA behavior. Never store policy/private information in browser storage or service-worker caches. Clear private screen state on hiding/navigation and recheck permissions on focus. Uncertain writes require explicit reload.
- Include migration/drift, authorization/CSRF/lifecycle/concurrency/corruption/expiry checks, browser verification and nonempty recovery compatibility. Report actual evidence and failures separately.

## F20 still required after this delivery

The subsequent founder continuation authorizes [the second F20 document-quarantine delivery](F20_DOCUMENT_QUARANTINE.md). Its implementation/checks are tracked separately at the top of the progress tracker; the first delivery's verified evidence above remains historical. It adds guarded synthetic-only intake/content validation, retained withdrawal history and evidence recovery, with normal collection/file access still disabled. It does not finish F20 or start F21.

Bounded document intake with category/purpose binding and retry/retained-byte limits; image and PDF validation/quarantine; actual scanner integration for evidence; safe derivative handling; dedicated context-bound, short-lived staff access with assignment/revocation/audit checks; photo-review access distinct from evidence; and interruption/corruption/unauthorized-access/restoration tests of those paths. Existing F10 photo processing is not proof these new paths exist. No evidence upload, original-download, staff-preview or approval endpoint is added in this first delivery.

Real collection, evidence viewing, scanner/provider activation, deletion schedules, publication and deployment remain unavailable. Future implementation must bind the exact policy revision and current owner/review/assignment/media context, enforce expiry after awaited reads, and preserve handled/invalidation history. F21 cannot start while mandatory F20 work remains unfinished.

The subsequent founder continuation authorizes [the third F20 document-scanning delivery](F20_DOCUMENT_SCANNING.md). Its checks are tracked separately. Normal collection/file access and actual scanner activation remain unavailable; safe document derivatives and dedicated temporary staff access still prevent full F20 completion.

The founder continued with [the fourth F20 private document-derivative delivery](F20_DOCUMENT_DERIVATIVES.md). It is verified with generated fixtures; actual results are tracked separately. Real intake/all evidence readers remain disabled, the scanner unconfigured and short-lived staff photo/evidence access still unfinished. No F21 or endpoint change.

The [fifth temporary staff-access delivery](F20_TEMPORARY_STAFF_ACCESS.md) is verified and closes the present F20 local software scope. Earlier incomplete/stop statements describe their historical deliveries. Real operating approvals, collection/readers and scanner/providers remain disabled; F21 has not started and F32 remains the endpoint. See the tracker for actual evidence.
