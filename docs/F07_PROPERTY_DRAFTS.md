# F07 — landlord onboarding and private property drafts

Authorized by the founder's “CONTINUE NEXT BASE ON SRS” after F06. This is the first scoped property-stage batch under SRS sections 10, 12–13, 32–36, 38–41 and sequence step 4. It does not implement the whole rental marketplace.

## Capabilities and boundaries

1. Active ordinary users with verified email may enable the non-privileged landlord capability using their current password and an explicit acknowledgement that this does not establish identity or letting authority. The server grants only landlord, retains tenant capability, records activation, revokes existing sessions/challenges and rotates the current session with the authoritative role snapshot. Staff cannot self-enroll; public registration still grants only tenant. Email/phone verification flags do not change. Publication will require all SRS checks in a later batch.
2. Active ordinary landlords may create, list, read, replace editable details and archive only their own private property drafts. Administrators receive no ownership bypass. Each draft represents a physical unit; no rental offer, costs, approval, public search, contact disclosure, photos/uploads or publication endpoint exists.

Drafts have an immutable UUID reference/owner and an editable label, property type, bedrooms, bathrooms, furnishing, public-area description, property description and restricted exact address. All fields except the label may be unknown/null. The initial property types are self-contained, flat and house. Text-only area descriptions do not establish approved pilot coverage; two founder-selected neighborhoods and a proper geography/coverage model remain future work. Nothing from a draft is publicly returned or rendered into initial page HTML.

## Integrity and security

- POST creation carries a client-generated UUID request ID, unique per owner. Replaying the same original payload returns the existing record; a different original payload with that ID returns 409. Only a digest of canonical creation fields is retained for comparison. Create retries never reset later edits or resurrect archived drafts.
- Updates/archive require the last seen positive version. Stale writes and edits to archived drafts return 409. Changes increment the version and record a minimal action/reference/version/time event without address, description or other user text. No hard-delete endpoint exists.
- Every property operation checks current account/session state, ordinary landlord permission and row ownership in the backend. Unknown and other-owner UUIDs return the same 404. List summaries omit exact addresses; details are owner-only. Suspended/closed accounts cannot access records even after guessing a UUID.
- Closure archives all remaining owned drafts in the same closure transaction and records archive events. Suspension blocks access without making anything public; reactivation requires fresh login as before. These are drafts, not the rental offers whose withdrawal will be implemented with listings later.
- Existing exact-Origin, bounded JSON/body, session-bound CSRF and no-store protections cover the new landlord API prefix. Durable quotas default to 60 property writes per account per 15 minutes and 5 onboarding password attempts per account / 30 per IP per 15 minutes. The local prototype caps total property records at 100 per owner to bound creation/closure work. These are recorded local defaults, not pricing or supply claims.
- Lock order is current user/session before owned property, consistent with closure. Identity connections are released before quota acquisition, then rechecked. Role activation serializes with login/suspension/closure under the user lock and revokes old sessions atomically.

## API contract

| Route | Input / access | Result / failures |
|---|---|---|
| POST `/auth/landlord-enrollment` | Current ordinary session, verified email, password, acknowledgement=true | 200 own account and rotated cookie; 400 password; 403 eligibility/CSRF/staff; 409 already enabled; 422 strict validation; 429 quota |
| GET `/landlord/properties` | Current ordinary landlord; page/page_size | Owner-only summary page (20 default, 100 max), has_more |
| POST `/landlord/properties` | CSRF; request_id plus strict draft fields | 200 created or idempotent draft; 409 reused key/draft limit |
| GET `/landlord/properties/{id}` | Current ordinary landlord and row ownership | Private details; 404 unknown/other owner |
| POST `/landlord/properties/{id}` | CSRF; expected_version and complete replacement of editable fields | 200 incremented draft; 409 stale/archived |
| POST `/landlord/properties/{id}/archive` | CSRF; expected_version | 200 archived draft; 409 stale/already archived |
| GET `/landlord/properties/{id}/events` | Same ownership and pagination checks | Minimal event page; no address/user text |

All routes use `/api/v1`. Unsigned requests return 401 (or 403 for invalid CSRF); authenticated non-landlords/staff receive 403. Validation is bounded and does not echo input. Database failures use sanitized 503 and transactional rollback. No role/owner/state/version override is accepted in editable fields.

## Verification and stop boundary

Use only synthetic records in the existing guarded project-owned PostgreSQL databases. Verify direct object access, tenant/staff denial, role/session rotation, concurrency, replay/stale writes, archive/closure, constraints, failure rollback, quotas, single-connection operation and migration round trip/drift. Run frontend lint/types/build, browser journeys and runtime smoke checks. Restore the local preview for founder review and report observed evidence honestly. Stop after F07. Fees, media, reviews/publication, approved geography, real delivery, production, staff administration and privacy fulfillment remain later batches.
