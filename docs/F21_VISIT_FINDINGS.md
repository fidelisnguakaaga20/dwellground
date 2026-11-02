# F21 seventh delivery: source-backed positive visit findings

Status: locally complete and verified on 2 November 2026 (decision 126).

The founder asked on 2 November 2026 that work continue to the next best batch after each verified delivery. This bounded delivery follows SRS 15, 17, 29 and 38–41. F21 remains in progress; the endpoint stays F32.

## What changes

- The independent property-visit check may now record `supports_review` or `inconsistent`, not only `not_established`. Each positive or conflicting visit observation must name one current prepared visit photograph. The photograph must come from the verifier's own consented appointment and appear in the existing temporary visit-photo viewer (sixth delivery).
- Saving requires a read of that photograph in the same signed-in session within the preceding fifteen minutes, made through a still-valid visit-photo grant whose binding matches the current appointment, consent, scan, rendering, duty, review, context and policy. It also requires explicit human attestation. Submission repeats the same-session recent-read check. A grant revoked after a valid read keeps its historical receipt but grants nothing new.
- A finding stores the visit-photo grant (`visit_grant_id`) separately from the existing document/photo evidence grant (`grant_id`). Exactly one source is allowed for a positive observation; a visit observation can never cite a document or listing photograph, and other checks can never cite a visit photograph. `visit_grant_id` enters the hash chain only when present, so all earlier finding history still verifies unchanged.
- Visit photographs are resolved and locked before the finding record, keeping the established order: verifier, owner, property, consent, photo, scan, render, then finding. Property withdrawal and closure use the same order.

## What does not change

- A finding stays preliminary and unreviewed: `check_passed` is false and nothing becomes publication-eligible. Independent administrator review, correction requests and approved outcomes are the next delivery; compensation metadata follows.
- Normal findings, scheduling, intake and readers, and the real scanner and providers, stay disabled. The guarded synthetic switches, the owned auth test database and fictional verified owners remain required.
- No free text, addresses, contact or identity values, or GPS are stored. Visit photographs remain private quarantine derivatives viewed only through the existing temporary grants; the finding API serves no files.
- Lifecycle cancellation, history bounds, terminal cancellation capacity, tamper detection and refusal of destructive downgrade continue to apply. Downgrade refuses while any finding cites a visit-photo grant.

## Checks

Meaningful backend cases for: positive and conflicting visit findings from a recent same-session read; rejection without a read, with a stale read, from another session, with a photograph from another property, cited for a non-visit category, or after the photograph or permission changed; submission after revocation needing a fresh read; tampering with the new reference; lifecycle cancellation; and downgrade refusal. Also a browser journey extension, migration and drift, code and frontend checks, a full backend run, recovery and normal preview restoration.
