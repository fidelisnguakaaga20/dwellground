# F22 third delivery: availability no longer invalidates reviewed content

Status: locally complete and verified on 4 November 2026 (decisions 135-136). See the progress tracker for evidence.

Fixes the limitation recorded after the first F22 delivery. Follows SRS 16 (moderation, availability and freshness are separate; reconfirming availability never overrides suspension, expired checks or unapproved edits) and 17 (7-day availability; server-side expiry).

## What changes

- The review context fingerprint (format 2) no longer includes the availability declaration version. Reconfirming, marking rented or pending, and letting availability lapse no longer make a submitted request look edited, so verifier assignments, findings, administrator reviews and approval candidates stay bound to it.
- A submitted request stays current while availability is stale or not "available". Submitting (and resubmitting) still requires a fresh "available" declaration.
- Unchanged safeguards: staff actions that already check the availability deadline (assignment, triage changes, rejection, visit scheduling) keep pausing while availability is stale and resume once the owner reconfirms; assignments read as stale during the lapse and bound again afterwards; publication requires fresh availability on every read.
- Format 2 changes every stored fingerprint, so existing submitted requests (synthetic local data only) read as changed once and need resubmission. This is fail-closed.

## Checks

Review tests for reconfirmation, rented, reconfirm-again and expiry keeping the request current while blocking resubmission; approval after reconfirmation before approval; the related assignment, triage, rejection, finding, visit, pilot and publication suites; full backend run, browser journeys, recovery and preview.
