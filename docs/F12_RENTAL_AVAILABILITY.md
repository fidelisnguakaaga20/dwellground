# F12 — private rental availability

Authorized by the founder's “CONTINUE NEXT BASE ON SRS” on 27 October 2026. This bounded batch implements one prerequisite of SRS sections 15–17 and implementation sequence step 5: owner declarations of rental availability. It does not submit, verify, approve or publish listings.

- One versioned declaration per rental offer, initially unknown. Owners can declare available, pending, rented or withdrawn. An existing private rental offer is required; incomplete drafts remain allowed.
- Available declarations expire after seven days by default (bounded server configuration). The backend checks the deadline on each read; no background task can extend it. The exact deadline is retained if configuration later changes. Reminders are deferred until delivery/notification work is scoped.
- Declarations bind the exact property and offer versions. Any subsequent property or rental-terms edit makes an available declaration ineffective until explicitly reconfirmed against the new versions. Nonavailable states never become available through an edit or expiry.
- Writes require an active landlord session, fresh owner checks, CSRF, existing write quotas and expected declaration/property/offer versions. User → property → offer → declaration locks serialize edits, withdrawal, archive and closure. Stale/replayed requests conflict rather than silently extending a deadline; owners reload after uncertain responses.
- Archive/closure withdraw existing declarations and record minimal versioned events in the same transaction. There is no automatic return from rented/withdrawn to available. Only an explicit version-checked owner declaration can change it.
- A private owner screen shows the backend status, confirmation and expiry, with immediate rented/withdrawn controls and clear reload/failure states. Private state stays in memory; PWA remains network-only.
- Minimal audit events retain actor, state, versions and timestamps, without addresses, messages or credentials. No public/staff data route is introduced.
- Tests cover exact expiry boundaries and changed versions, direct API permissions/CSRF/strict inputs/limits, concurrent and stale writes, archive/closure/rollback, migration constraints and preservation, browser transitions and mobile layout.

Real phone installation, live mail, scanning operation, evidence review, approved geography, reminders and publication remain separately scoped. Completion evidence belongs in the progress tracker; stop after F12 checks/reporting.

Completed 27 October 2026: 29 focused tests, 417 full backend tests and all 22 browser journeys passed. Migration/drift, lint/build/types, code/dependency consistency, runtime smoke, private database/media restoration and offline catalog checks passed. Normal local preview restored with scanner unconfigured. See the tracker for timings, logs, corrected test navigation race, initial suite timeout and recovery limitations. No publication, deployment or later feature work.
