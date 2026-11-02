# F26 second delivery: assignments, corrections and labels

The founder approved finishing F26 on 1 November 2026 (decision 123). This bounded local delivery completes the remaining M1 requirements in SRS sections 10, 22 and 23. It uses synthetic data only. Writing stays behind the existing default-false switch, usable only in the owned authentication test database.

## In scope

- **Reporter assignments.** An administrator assigns one eligible sole-role MFA field reporter to one catalog place and category, with a due date no more than 90 days ahead, and optionally to correct one approved note. A reporter submits only against their own open, undue assignment. Approval completes the assignment; a rejected or withdrawn note leaves it open. An assignment with a note in review cannot be cancelled.
- **Public correction requests.** A signed-in ordinary tenant may request a correction to a note that is currently public, choosing a structured reason and writing a short private explanation with no contact details.
- **Correction review.** An administrator moves a request to under review, upholds it or dismisses it with a structured reason. Upholding may also retract the note from public pages, for example when it holds personal details. An upheld note is rechecked through a new correction assignment: submission, review, verification where needed, then approval or rejection and publication.
- **Dispute labels.** Each public note shows undisputed, under review or disputed. Only an administrator's action changes this label, so one account cannot mark a note by submitting a request. Requests never appear publicly and carry no requester identity to staff screens.
- **Corroboration labels.** When approving a note, the reviewer may record that it independently supports a current approved note from a different submitter in the same place and category. Both notes then show "Multiple independent sources" while the partner stays approved and current; otherwise a note shows "One source". The label is recomputed on each read.
- **Correction trail.** A note that replaced an earlier one shows that it is a corrected note. Earlier versions stay retained, not public.

## Boundaries

- Assignments, requests and their events are retained in hash-linked history covered by the recovery audit. Nothing is deleted.
- A replacement approval closes open requests on the replaced note as superseded, in the same transaction.
- Lock order is assignment, then observation, then related observations in identifier order, then correction requests.
- Correction requests are limited per account and rate limited. Reads of unpublished notes are not revealed: a request against a note outside the current pilot decision gets "not found".
- Contributor compensation, photographs, attachments, maps, numeric commute times, fares, public profile pages, real observations and real areas remain out of scope. There are no numeric written values, so the SRS outlier rule has nothing to act on yet and stays for M2 data.

## Checks

Run permission, MFA, CSRF, stale-version, concurrency, lock-order, uniqueness, public-label, non-leak, retraction and supersede cases; tampering and nonempty restoration; a browser journey with synthetic data; the full backend suite and all browser journeys; migration and drift checks; then normal preview with modes off. Record actual results and stop.

Status: locally complete and verified on 2 November 2026 (decision 124).
