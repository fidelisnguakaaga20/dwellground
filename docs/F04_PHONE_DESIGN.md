# F04 — synthetic phone verification

The founder authorized the proposed F04 batch on 26 October 2026: synthetic numbers, local test codes, expiry/attempt limits, basic screens, migrations, security checks and tests. SRS v4.0 §11, §35, §36, §38 and §41 apply. This does not authorize live SMS, staff MFA, property work, production or verified-number reassignment.

## API and prerequisites

All endpoints are under `/api/v1/auth/phone-verification`:

| Method/path | Input | Behaviour |
|---|---|---|
| GET root | No input | Own verified number or pending number/expiry/attempt count, with no code or verifier |
| POST `/request` | `phone`, `password` | Active ordinary session, verified email, current-password check, normalized synthetic number; generic 202 acknowledgement |
| POST `/confirm` | `code` | Same active requesting account/session; single-use eight-digit code; successful own-account verification |

The existing Origin, CSRF, JSON, bounded body, no-store, account-state and staff-role checks apply. Extra fields are forbidden. Public registration cannot set a number, verification status or roles. The existing profile contract retains only its verification boolean; the full number is accessible only through the authenticated own-phone status endpoint. Initial page HTML contains no private profile, pending number or code. A pending challenge from another session is not returned or accepted.

The local sink accepts only canonical `+447700900000` through `+447700900999`, allowing ASCII spaces/parentheses/hyphens on input. These are the international representation of Ofcom's fictional mobile range; see [Ofcom's drama number guidance](https://www.ofcom.org.uk/phones-and-broadband/phone-numbers/numbers-for-drama). Using this range is a test-data safeguard, not a change to DWELLGROUND's Abuja market. Nigerian and other real numbers are rejected in this batch. Live Nigerian normalization, provider selection and delivery require a later authorized slice.

## Code lifecycle and persistence

- Generate an eight-digit code using the cryptographic secrets generator; preserve leading zeros.
- Expire after five minutes. Allow at most five guesses for a challenge. Persist wrong guesses and exhaustion even when the API returns an error. No automatic verification on delivery or request.
- Require at least 60 seconds between requests. Reissue creates a new challenge identity and replaces the earlier challenge only if the delivery/database transaction succeeds. Requests do not alter verified-contact flags or grant permissions.
- Store only a purpose/account/session/phone/challenge-bound HMAC-SHA256 verifier in PostgreSQL. An independent random secret key is generated into ignored `backend/.env` by the local database helper and preserved across restarts. This prevents a database-only attacker from cheaply enumerating short codes without the separate key. A missing key disables issuing/confirming, with a sanitized 503. Key rotation invalidates pending codes; production key management is deferred.
- Serialize account operations with the existing user-before-session locking order, then lock the account's challenge. One pending challenge row per account. Correct verification consumes it once; wrong-session/wrong-account submissions cannot consume or decrement the owner's challenge.
- Successful confirmation atomically writes the canonical verified number and UTC timestamp, consumes the challenge, and adds a minimal `phone_verified` audit event. No code, number, password or unnecessary source data is written to the audit row.
- Enforce a unique nullable verified-number constraint and paired number/timestamp checks. Concurrent initial claims have one winner. A failed unique claim consumes the loser's challenge and returns a generic invalid/unavailable response; it never transfers ownership or reveals the owner. Verified-number replacement, release and reassignment have no API in F04.
- A password reset invalidates pending phone challenges as well as sessions/email challenges. Previously verified phone ownership remains intact. Logout or session expiry prevents confirmation using the old session; a new session must request a fresh code.

## Abuse controls

Request limits default to 30/IP/hour, 5/account/hour and 5/normalized number/hour. Confirmation defaults to 30/IP/15 minutes, in addition to the five-attempt challenge limit. Independent database transactions commit counters before credential decisions, so failures and app restarts do not reset them. Authentication first resolves the account, releases its connection for quota accounting, then rechecks the session/account under lock before issuing a code. No request holds one database connection while waiting for another; a one-connection-pool regression check covers this. Forwarded headers remain untrusted. The sixty-second cooldown is server-enforced; there is no client-only security check. Malformed codes fail schema validation and cannot constitute a successful guess.

Request acknowledgements do not disclose another account's identity. Perfect timing equivalence and hiding all ownership inference from an authenticated requester are not claimed: filesystem delivery, pending-status visibility, and infrastructure failures can differ. This remains a synthetic local prototype, not a public anti-enumeration assurance.

## Local delivery and user experience

Messages are JSON files in ignored `.local/sms`, containing synthetic recipient, code, challenge identity and timestamp. Tests use temporary `.cache/` directories and clean them afterward. There is no public inbox API, SMTP/SMS client, outbound provider, real-number override or delivery credential. Filesystem access gives access to test codes; this is not production secret storage. Developer message retention remains manual.

Delivery occurs before the database transaction commits, using the same file-writing mechanism as F03. Write failure rolls back reissue and leaves any earlier valid challenge intact. A later database failure can leave an unusable local message. Production requires an explicitly authorized transactional outbox/worker with retries, monitoring, provider review and retention policy.

The account page links to `/verify-phone`. The page redirects guests, guides email-unverified accounts, requests the current password, clears submitted password/code fields, shows pending expiry/remaining guesses, supports requesting a replacement, and displays the verified number only to its owner. It rechecks state on focus/revisit. Codes are submitted in POST bodies; none are in browser storage or URLs. The page is dynamic and no-store.

This verifies only a synthetic local workflow. It does not prove control of a real telephone, implement MFA, log anyone in by phone, enable phone recovery, assign roles or implement rental/contact capabilities.

## Migration and remaining work

`0004_phone_verification` introduces the number column, unique/pair/format constraints, a phone challenge table and audit action. It refuses inconsistent pre-existing F03 phone timestamps rather than fabricating a number. Downgrade drops F04 challenges/number storage, clears phone timestamps and removes F04-only audit events; rollback verification uses only isolated synthetic databases.

Before real-data operation, resolve number recycling/reassignment, secure factor changes, notifications, privacy/retention, real delivery, proxy-aware throttling and provider failure procedures. Staff MFA remains separate and staff sign-in stays blocked.

Security reference: [OWASP OTP handling and storage](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html#one-time-password-otp-handling-and-storage), reviewed for short lifetime, single use, attempt limits, secure randomness, replacement and avoiding plaintext code logs.
