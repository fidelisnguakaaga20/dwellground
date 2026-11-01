# F06 — ordinary-account suspension and closure requests

Authorized by the founder's “continue next” instruction after the F05 report and local preview. Implements the remaining suspension/closure-request capabilities in SRS sections 10–11, with session and record controls from sections 35–39 and acceptance checks from section 41. This is a synthetic local batch, not deployment or production privacy processing.

- Administrators and privileged administrators with an existing valid MFA session may list ordinary accounts and suspend/reactivate them. Accounts with any staff role, including founder-private, are outside this interface and return the same not-found response as unknown IDs. No staff creation, role changes, staff suspension or factor recovery is introduced.
- Ordinary signed-in users may request their own closure with their current password and explicit `CLOSE` confirmation. The transaction records a pending privacy request, closes access immediately, revokes every session and consumes pending email/reset/phone challenges. This is not a claim that records, backups or evidence have been deleted. There are no property/listing tables yet; future listing/publication work must enforce current owner status and withdraw offers as part of closure.
- Suspension and reactivation use an expected account lifecycle version. Stale or invalid transitions return 409. Reactivation never revives revoked sessions or consumed tokens. Closed accounts cannot be reactivated through this interface.
- Changes and pending closure requests are transactional. Minimal lifecycle events record actor ID, subject ID, action, bounded reason code, resulting version and UTC time; no free-text reasons, passwords, contact data, tokens or evidence. Only authorized administrators may read ordinary-account history. No founder-private records are exposed.
- All mutations retain existing exact-Origin, JSON/body, session-bound CSRF and durable quotas. Closure attempts have per-account/IP password-guess limits. Account listing/history are paginated (20 default, 100 maximum) and private responses are not cached. Backend checks remain authoritative.
- User-row locking serializes login, reset, phone verification and lifecycle operations. Administrator operations lock the staff actor before the ordinary subject; subjects cannot act as staff actors in this batch, avoiding opposite-direction account locks. Future role-management operations must revisit lock ordering and revoke sessions.

## Local runtime repair

Windows now reserves the previous project port 55432. Move the same workspace-owned cluster and guarded commands to fixed loopback port 15432, preserving databases and credentials. Update only this project's three ignored database URL ports after verifying their original host, port, role and database names. Keep the original PostgreSQL Windows service untouched. Test guards still verify the exact dedicated database name, port, workspace data directory and known tables before cleanup.

## API contract

All routes are below `/api/v1/auth`; responses use the existing private/no-store middleware. Mutation inputs reject extra fields. Account IDs are UUIDs.

| Route | Access and input | Successful result | Expected errors |
|---|---|---|---|
| POST `closure-request` | Active ordinary account, CSRF, current password (1–128 characters), exact confirmation `CLOSE` | 202; pending request, closed access, revoked sessions/challenges, minimal event and cleared browser cookie | 400 wrong password; 401 unsigned; 403 invalid CSRF/staff; 422 invalid input; 429 quota |
| GET `admin/accounts` | Current administrator MFA session; page/page_size | 200; ordinary-account ID/name/email/status/version/request timestamp only, plus pagination/has_more | 401 unsigned; 403 unauthorized; 422 invalid pagination |
| POST `admin/accounts/{id}/status` | Administrator MFA, CSRF; active/suspended, nonnegative integer expected_version, security_review/policy_review | 200; updated account, incremented version, minimal event, revoked credentials | 404 unknown/staff subject; 409 stale/unchanged/closed transition; 401/403/422/429 as above |
| GET `admin/accounts/{id}/events` | Administrator MFA and ordinary subject; page/page_size | 200; actor/subject IDs, action, bounded reason, version, timestamp and pagination | 404 unknown/staff subject; 401/403/422 as above |

Default closure limits: 5 per account and 30 per direct IP per 15 minutes. Administrator status mutations allow 60 per actor per 15 minutes, including authorized attempts that fail a state precondition. Quotas commit separately before the state transaction and survive failures/restarts. Identity is rechecked after quota acquisition. Database failures return the existing sanitized 503 and roll back state/events/revocation together. Middleware also rejects unapproved origins, non-JSON/oversized bodies and cross-origin fetch contexts.

Closure requests are not available to suspended/closed accounts through this authenticated prototype; a separately approved identity/privacy assistance route remains necessary for such cases. Existing verified-contact ownership is retained until a future controlled privacy/reassignment procedure, not silently reassigned.

## Verification plan and boundary

Use real isolated PostgreSQL for closure/password/CSRF checks, concurrent state changes, revocation and non-restoration, ordinary/staff/founder access boundaries, durable limits, sanitized events and migration round trip/drift. Exercise closure and administration in the built frontend with synthetic browser accounts. Run Python lint/format, frontend lint/types/build, database readiness and smoke checks. Record observed results, including failures, in the progress tracker.

Staff-role/status administration, factor replacement, privacy-request fulfillment/deletion/retention, verified-phone reassignment, property features and deployment remain later work. Stop after this batch is checked and reported.

The `RESTRICT` account references deliberately preserve pending requests and lifecycle history against accidental user deletion. They do not settle retention law or authorize indefinite storage. A future approved erasure/anonymization workflow must explicitly handle these references and justified minimal history. Downgrade removes F06 request/history tables and version counters, while preserving account status and revoked credentials; it is not a production recovery procedure.
