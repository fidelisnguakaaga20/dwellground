# F21 eighth delivery: independent administrator review of findings

Status: locally complete and verified on 3 November 2026 (decision 128); F21 remains in progress.

Continues under the founder's 2 November 2026 instruction to move to the next best batch after each verified delivery. Follows SRS 15 ("A field verifier submits findings. An authorized administrator makes the publication decision"), 16 and 29 (assignments record a review result). F21 remains in progress; the endpoint stays F32.

## What changes

- A new sole-role MFA administrator capability, `verification_findings:review`. Only the administrator who assigned the current accepted duty can review that property's findings, using the existing administrator review context. Verifiers, owners, privileged administrators and mixed-role accounts cannot.
- For each current submitted finding the administrator either **accepts** it or **returns** it for correction with one structured reason: source unclear, wrong source, outcome not supported, or new visit needed. Free text is not stored.
- Accepting a "Supports further review" or "Evidence conflict" finding requires the administrator's own read of the same source in the same signed-in session within fifteen minutes. The read goes through their own temporary grant whose binding equals the finding's binding: the evidence viewer for identity, authority and photo/location, or the visit-photo viewer for the visit. The administrator's grant is stored separately (`review_grant_id` or `review_visit_grant_id`). Accepting "Not established" needs no source.
- Review events are appended to the existing hash-linked finding history (`accepted`, `returned`). They copy the submitted snapshot exactly, so the reviewed observation cannot change. New fields enter the hash only when present, so earlier history still verifies.
- A finding shows its review result: unreviewed, accepted or returned (with the reason). A check counts as **passed** only while an accepted "Supports further review" finding remains current: same duty, review, context, policy and source, and before its expiry. An accepted conflict is shown as a failed check; an accepted "Not established" is shown as not passed.
- After a return, or to renew an accepted check, the verifier saves a fresh draft; the earlier version stays in history. Withdrawal applies only to drafts and submissions. Lifecycle cancellation also cancels accepted results.

## What does not change

- No listing becomes publication-eligible: publication also needs F22 and the other SRS 15 prerequisites. `publication_eligible` stays false.
- Normal findings, readers, scheduling and intake, and the real scanner and providers, stay disabled; the guarded synthetic switches and owned auth test database remain required.
- Administrator review grants no new file access; it uses the existing temporary viewers and their audit trails.
- Compensation and payment-status metadata remain the next F21 delivery. No F22.

## Checks

Backend cases for permissions and roles; accept and return; source-read requirements (none, wrong session, stale, other binding); stale or expired findings that cannot be reviewed; verifier renewal after return; passed and failed labels; lifecycle cancellation of accepted results; tampering and recovery; concurrency of accept against withdraw; downgrade refusal. Also an administrator browser journey, migration and drift, code and frontend checks, a full backend run, recovery and normal preview restoration.
