# F02 — registration and sessions

Date: 25 October 2026. SRS v4.0 sections 10–11, 33–41, and 43.

## Authorization and boundaries

The founder authorized registration and secure login/logout sessions, necessary migrations, basic screens, security checks, and tests. This supersedes the historical F01-only restriction. No deployment or property features. No live personal data or messaging providers.

Two capabilities: (1) create an ordinary unverified account; (2) sign in/out with revocable server-side sessions. Email/phone verification, recovery, staff MFA, and role-management interfaces are deferred. Staff roles cannot sign in before MFA exists. Registration never accepts client-assigned roles or verification state.

## Data

An explicit migration adds users, user_roles, auth_sessions, auth_rate_limits, and minimal auth audit events. PostgreSQL enforces canonical-email uniqueness, allowed states, role uniqueness, foreign keys, and positive timeouts/counters. New users receive only the tenant capability. Email/phone verification timestamps remain null.

Passwords: 15–128 characters, no trimming or silent truncation, Argon2id (64 MiB memory, time cost 3, parallelism 1), with bounded concurrent hashing outside the async event loop. Unknown accounts undergo a dummy hash verification. Syntactically valid duplicate/new registrations receive the same generic 202 response and both perform hashing; existing credentials are never overwritten.

Opaque session secrets are generated with 256 bits of entropy; only SHA-256 verifiers are stored in the database. The browser receives a host-only HttpOnly, SameSite=Lax cookie. Normal session cookies have no persistent Max-Age; Remember Me is off by default and optionally sets a 30-day lifetime. Backend absolute and idle deadlines are authoritative (24h/12h ordinary; 30d/7d remembered). Login revokes the anonymous pre-login session and issues a new secret. Logout revokes the current session; logout-all revokes every session for that account. Active state, current roles, revocation, and deadlines are checked server-side on authenticated requests.

## CSRF and local transport

GET `/api/v1/auth/csrf` establishes a short-lived anonymous session or reuses the current session, and returns a session-bound HMAC-SHA256 CSRF token. This token is derived using the opaque session secret, is not an authentication credential, and is held only transiently by the frontend. A database lookup also confirms that the corresponding session is live. Arbitrary or injected unsigned cookies cannot establish an authenticated identity.

POST endpoints require an explicitly allowed Origin, JSON Content-Type, a matching `X-CSRF-Token`, and the live session cookie. Cross-site fetch metadata is rejected. Allowed origins are configured, never derived from untrusted forwarding headers. Authentication request bodies are capped at 16 KiB; validation responses do not echo request inputs. Auth responses are no-store.

Cookies may be non-Secure only for this loopback HTTP development/test setup. Enabling Secure uses __Host-prefixed cookie names. HTTPS and public production configuration remain a launch prerequisite, not a claim about this local prototype. No credentials are stored in browser localStorage/sessionStorage or returned in JSON.

## Throttling and audit

Atomic PostgreSQL counters limit CSRF bootstrap by source address, registration by source address, and login by both source address and normalized account identifier. Rejected credential attempts commit their counters; concurrent requests cannot reset a limit. Forwarded-address headers are not trusted. Hashed bucket keys are pseudonymous, not a claim of anonymization. The shared local reverse-proxy address means public proxy-aware throttling still needs a reviewed production design.

Audit events contain account IDs, action names, and UTC dates, never passwords, raw session secrets, CSRF tokens, or request bodies. Expired session/rate records require a later approved retention/cleanup policy before public use.

## API and interface

- GET `/auth/csrf`: live anonymous/authenticated bootstrap token.
- POST `/auth/register`: full_name, email, password; generic 202 result.
- POST `/auth/login`: email, password, remember_me=false; cookie plus own public account profile.
- GET `/auth/me`: own account only; 401 otherwise.
- POST `/auth/logout`: revoke current authenticated session and clear cookie.
- POST `/auth/logout-all`: revoke all own sessions and clear cookie.

Prefix: `/api/v1`. No user-ID selectors, profile-edit endpoint, role-assignment endpoint, verification shortcuts, or account-recovery implementation.

Screens: `/register`, `/login`, and `/account`, plus homepage links. The account page obtains data from protected backend APIs; its initial HTML contains no private profile. Unauthenticated navigation returns to login. Forms are accessible, password-manager friendly, handle pending/error/success states, and explicitly request synthetic details for this local prototype. No fake property actions.

## Verification

Use the workspace-owned PostgreSQL cluster and a separate `dwellground_auth_test` database. Before schema changes or cleanup, tests verify cluster directory, loopback port, and exact test database name. Keep the original foundation test database separate.

Test migration up/down, uniqueness and concurrent duplicates, canonical emails, Argon2 storage, generic failures, injected privilege fields, SQL/XSS-like input, session hashing/rotation/expiry/revocation, disabled accounts, blocked staff login, CSRF/content-type/origin/body limits, durable throttles, and safe errors. Verify forms and cookie handling in an actual browser through the Next.js proxy, plus lint/type/build and dependency checks. Stop all temporary services afterward.

## Primary guidance consulted

- https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html
- https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html
- https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html
- https://argon2-cffi.readthedocs.io/en/stable/howto.html
