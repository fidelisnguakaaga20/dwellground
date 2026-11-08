# Foundation decisions



Recorded 25 October 2026. These implement SRS v4.0 within batch F01, not new product scope.



1. **Single web stack:** Next.js App Router, React, TypeScript, Tailwind. The FastAPI backend owns future business rules. No Vite application.

2. **Foundation endpoints only:** `/api/v1/health/live` checks the process; `/api/v1/health/ready` checks PostgreSQL and the actual Alembic migration heads. Unconfigured, unreachable, or unmigrated databases return HTTP 503 without credentials or raw error details.

3. **No premature tables:** The initial Alembic revision records an empty foundation baseline. It creates no users, listings, subscriptions, or other product tables. Schema creation is explicit, not performed at application startup.

4. **Local database isolation:** A PostgreSQL 18 service exists on the machine, but it belongs to the user's environment and is not used. Docker is installed but stopped. The local helper uses the installed PostgreSQL binaries to create a separate cluster under ignored `.local/postgres/`, listening only on `127.0.0.1:55432`. Its development and test databases are independent of the existing service.

5. **Development credentials:** The helper generates credentials in ignored `backend/.env`. No real credentials belong in committed examples, log messages, frontend configuration, or documentation. The project-local database role is for local development only; production access and least-privilege roles are later work.

6. **Runtime baseline:** Use the installed Python 3.14 and Node.js 24. Dependency versions are resolved from their public package registries, pinned in locks, and verified locally. Broader runtime/platform support is not yet claimed.

7. **One browser origin:** Next.js forwards `/api/v1/*` to the configured backend origin. No permissive cross-origin policy or browser authentication implementation is introduced in this batch.

8. **Honest placeholder:** The homepage is an explicitly unfinished shell without fake inventory, metrics, contact actions, or data. It is marked not to index. This is not an approved product design or public launch.

9. **Verification:** Database migration round-trip tests may operate only on the project-local database named `dwellground_test`. Other database URLs are refused by the integration test. Runtime smoke processes are started temporarily and stopped afterward.

10. **Future scope:** Authentication, migrations for product tables, sessions, MFA, workers, media services, CI hosting, and production configuration require future authorized batches. No production readiness claim is made.

11. **Windows process handling:** PostgreSQL startup redirects detached output away from captured pipes, uses hidden child processes, and has bounded command timeouts. Client commands disable password prompting and user psql startup scripts. Stopping preserves the cluster; the existing Windows PostgreSQL service is never controlled by this helper.

12. **Verified quality tools:** ESLint 10.13.0 with the compatible Next.js configuration, strict TypeScript, Ruff, and asynchronous ASGI tests. Exact installed packages are locked. The only final pytest warning concerned generated-cache permissions, not application behaviour or integration results.



## F02 — authorized 25 October 2026



The founder's later F02 instruction supersedes F01's historical no-auth restriction. F01 decisions/evidence above describe the earlier snapshot.



13. **Scoped auth slice:** Registration and browser sessions only; no providers, recovery, MFA, property tools, or deployment. New accounts are unverified tenants. Privileged staff authentication is explicitly blocked until MFA exists.

14. **Backend security:** Argon2id hashing off the event loop, 256-bit opaque sessions with hashed persistence, server expiry/revocation, session-bound HMAC CSRF tokens, strict Origin/JSON/body checks, persistent PostgreSQL throttles, and minimal successful-auth audit records. Generic registration/login failures avoid disclosing account existence through response bodies/statuses.

15. **Local transport:** Non-Secure cookies are permitted only for explicit loopback development/test origins. HTTPS mode uses host-prefixed Secure cookies. This is not production configuration or a public authentication release.

16. **Schema and testing:** A new explicit auth migration and a separate guarded `dwellground_auth_test` database preserve the foundation test database's purpose. Cleanup cannot run unless isolation checks passed. Alembic uses the PostgreSQL default-schema identity so schema-drift checks do not incorrectly propose removal of its own version table.

17. **Browser checks:** Playwright tests are under `frontend/tests/e2e` so Node dependency resolution uses the frontend package. They exercise the real built application and proxy in a fresh headless installed-Edge profile. Browser bundles need not be downloaded on this machine. UTF-8 artifacts are retained while console summaries are safely printable on Windows.

18. **Remaining work:** Verification delivery, recovery, MFA, status-management workflows, role-management workflows, production hardening, and retained-record cleanup remain later authorized work. F02 does not collect live customer information.



## F03 — authorized 26 October 2026



The founder explicitly authorized email verification and secure recovery with synthetic data and local test mail only. This supersedes F02's deferred-work restriction only for this slice.



19. **Local sink only:** JSON messages in ignored `.local/mail`, test messages in temporary `.cache/` directories; reserved example domains only. No real email, network mail transport, provider credentials, worker, or HTTP mailbox endpoint. Filesystem access exposes these synthetic bearer links. Live delivery requires later authorization and transactional outbox/retry/provider/retention decisions.

20. **Challenge lifecycle:** 256-bit random tokens, SHA-256 verifiers in PostgreSQL, explicit purpose and email binding, 24-hour verification / 15-minute reset expiry, replacement invalidation and single-use confirmation. User-before-challenge lock order serializes request/replay races. Minimal audit events and migration `0003_auth_challenges`.

21. **Recovery boundaries:** Active ordinary accounts only; staff/disabled recovery blocked. Reset applies the registration password policy, revokes every account session and outstanding challenge, does not change verification flags, and requires normal login afterward. Verification changes email only. Phone/MFA, role administration and properties remain unimplemented.

22. **Browser handling:** Fixed loopback links use fragments; pages clear them after hydration, handle repeated links in the same tab, and retain tokens only in memory. Explicit POST confirmation with existing CSRF/Origin controls; dynamic no-store pages with no-referrer headers. Local mailbox delivery precedes database commit; failure rolls back changes, but a later commit failure can leave an unusable message. This limitation is documented and cannot be carried into production delivery.

23. **Anti-abuse:** Persistent per-account/IP request limits and shared confirmation limits; generic accepted responses, normalized emails, no trusted forwarded headers. Ordinary request paths use a 300ms minimum duration. Filesystem/database failures may return a generic 503; full timing equivalence during failures/contention is not claimed.



## F04 — authorized 26 October 2026



The founder authorized the proposed phone-verification batch with synthetic numbers and local test codes. F03's no-phone restriction is historical; live delivery, staff MFA and property work remain unauthorized.



24. **Initial enrollment only:** Active ordinary accounts require verified email and password reauthentication to request a code. The current requesting session is required to confirm it. No phone-based sign-in/recovery, verified-number change or reassignment. A database unique constraint prevents simultaneous ownership and never transfers a verified number to another requester.

25. **Synthetic test range:** Only Ofcom's documented fictional mobile range, in canonical `+447700900000`–`+447700900999` form. Formatting whitespace/parentheses/hyphens normalize; real Nigerian and other numbers are rejected. This is a local-data safeguard, not a market change. Local messages live under ignored `.local/sms`; no real SMS transport or HTTP inbox.

26. **Short-code security:** Eight random digits, five-minute lifetime, five durable attempts, one use, sixty-second resend cooldown, and persistent IP/account/number limits. An independent generated OTP key in ignored `.env` produces account/session/challenge/phone-bound HMAC verifiers. Missing key fails closed; rotation invalidates pending codes. Password resets invalidate pending phone challenges.

27. **Own-account screens and persistence:** Three scoped auth endpoints, an explicit phone migration, private no-store status/page and minimal successful-verification audit events. Quota accounting releases the account connection and rechecks authentication before issuance; the flow is verified with a one-connection pool. Delivery uses F03's local filesystem transaction arrangement with its documented unusable-message limitation; production delivery/outbox and reassignment require later authorization. See `F04_PHONE_DESIGN.md`.



## F05 — authorized 26 October 2026



The founder instructed “continue next stage base on srs”. F05 continues accounts with staff MFA and permission foundations, not property development or deployment.



28. **No public staff creation:** Only a guarded local command creates new synthetic staff accounts with an explicit M1 staff role. It verifies actual development DB name, loopback port, workspace cluster, schema and migration head. Existing accounts cannot be promoted/overwritten. Activation tokens are hashed in PostgreSQL and stored only in ignored local invitation files; passwords use hidden prompts. This is not production staff approval/role administration.

29. **MFA proof before staff login:** PyOTP TOTP, encrypted seeds via cryptography/Fernet with a separate generated ignored key, password-plus-invitation enrollment, session-bound fifteen-minute setup and five attempts. Confirmation consumes the invitation and discloses eight random single-use backup codes once. No factor-replacement or code-regeneration bypass is added.

30. **Sessions and replay:** All authenticated sessions carry role fingerprints. Staff requires a confirmed factor and fresh TOTP or backup code, with last-counter replay rejection and transactional one-time backup consumption. Staff ignores Remember Me and has twelve-hour absolute / fifteen-minute idle limits. Current roles/state/factor are rechecked; MFA cannot be claimed through client fields. F05 migration revokes older authenticated sessions rather than inventing a role snapshot.

31. **Explicit permissions:** Staff access does not imply administrative audit access. Both administrator roles can read sanitized paginated authentication audits, excluding founder-private actors. Founder-private capability is explicit and never inherited by admin rank. There is no founder investment workspace or role-grant API in this batch.

32. **Remaining account operations:** Production staff approval, role/status management, suspension/closure requests, factor replacement, backup-code regeneration, privileged password recovery and key/incident procedures need separately scoped follow-up work. Staff remains excluded from ordinary email/phone recovery flows. Source/operator access is an infrastructure trust boundary.

33. **Verification and dependencies:** Maintained PyOTP 2.10.0 and cryptography 50.0.2 added and locked. Browser checks use an independent test-only RFC 6238 client; test staff invitations/accounts exist only in the guarded synthetic test database and temporary mailbox. No external QR service, real messages, production resources or public deployment.



## F06 — 26 October 2026



The founder instructed “continue next” after F05 and the local Chrome preview. F06 completes ordinary-account suspension/reactivation and own closure requests from SRS section 11, with scoped screens, migrations and security checks. It does not authorize all remaining accounts work or property features.



34. **Lifecycle scope and authority:** An MFA-authenticated administrator or privileged administrator can manage only accounts whose nonempty role set is entirely tenant/landlord. Staff, mixed staff/ordinary, founder-private and unknown targets are hidden from these lists and object operations. No role assignment, staff suspension/closure or founder-private inheritance is added. Every backend operation checks current permissions; UI visibility is only guidance.

35. **Atomic transitions and closure requests:** Ordinary users confirm their current password and `CLOSE` before a closure request closes access. Minimal pending requests and actor/subject/action/reason/version events are stored transactionally. Suspension, reactivation and closure consume pending contact/reset challenges and revoke sessions. Reactivation never restores earlier credentials. Expected versions reject stale admin writes; closed accounts cannot be reopened through this API. Deletion/retention fulfillment requires an approved future procedure. No property tables exist yet; future offers must honor owner status and be withdrawn on closure.

36. **Project port repair:** Windows reserved the old loopback port 55432. The same workspace cluster now uses fixed port 15432; local helper, test/provisioning guards and `.env.example` agree. Only the three validated ignored project database URL ports were changed; credentials and databases were preserved. No system port reservations, existing PostgreSQL service or other application's resources were changed. Historical F01–F05 port references remain evidence of their original runs.



## F07 — 26 October 2026



The founder instructed “CONTINUE NEXT BASE ON SRS”. F07 begins SRS sequence step 4 with landlord onboarding and private physical-unit drafts, rather than treating all property-stage features as one batch.



37. **Non-privileged landlord activation:** An active ordinary account with verified email confirms its current password and acknowledges that no identity/letting-authority check is conferred. The server adds only landlord, retains tenant, records activation, revokes prior sessions/challenges and rotates to a standard session. Public registration still grants only tenant; staff cannot self-enroll. No contact-verification flag is changed.

38. **Drafts before offers:** A property is a physical unit; F07 records only private drafts/archives, incomplete except for a label. Unknown counts/fields remain null and zero remains distinct. No approved pilot coverage is invented: area descriptions are private draft text until selected neighborhoods and proper geography are implemented. There are no rental terms/costs, photographs, evidence, review or publication yet.

39. **Ownership and integrity:** Every operation checks current ordinary landlord permission and row ownership; administrators have no bypass. Address-free list summaries, owner-only private details, sanitized action/version events, expected-version writes, per-owner creation request IDs/digests, a 100-total-record local cap and durable quotas protect the draft workflow. Closure archives remaining drafts transactionally; suspension blocks access. This does not implement future rental-offer withdrawal or data erasure.

40. **Protection and testing:** Existing Origin/JSON/body/CSRF/no-store middleware now covers the landlord API prefix as well as auth. The guarded test helper clears new child records before users. Browser-only registration/CSRF quotas are explicitly higher to accommodate thirteen synthetic journeys; default quota behavior remains covered by backend tests. No dependencies, real providers, hosted storage, system services or production resources are added.



## F08 — 26 October 2026



The founder again instructed “CONTINUE NEXT BASE ON SRS”. F08 continues sequence step 4 with private rental-offer terms and exact move-in costs from sections 13–14, not publication or payments.



41. **Separate offer and atomic lifecycle:** Offers have their own UUID/version and itemized charge rows, linked to a physical property. A PostgreSQL partial unique index permits at most one current non-archived offer per unit. Expected_version=0 creates and a positive version replaces all terms/charges atomically; stale and uncertain retries must reload. Property archive/closure also archives offers and records minimal events. No public state, independent reopening or availability claim is introduced.

42. **One authoritative calculation:** Integer kobo/explicit NGN in backend/database/API, exact decimal-text conversion in the UI. Annual-equivalent rent, required upfront rent and mandatory move-in cash remain distinct. Mandatory due-before amounts are counted once, refundable deposits are an included subset, and optional amounts are excluded. Unknown required disclosures produce issues and a null total. Agency charge is fixed at zero; standard categories require explicit disclosures and other mandatory costs require names/declaration.

43. **Draft completeness and bounds:** Cost completeness concerns saved mandatory cash disclosures only and cannot grant verification/publication. Nullable fields preserve unknowns. Prototype bounds are month/year periods, 1–24 upfront periods, 20 charge rows and 100 trillion kobo per amount, with derived totals below JavaScript's safe integer limit. No tenancy-term recommendation, market-price default, platform fee or financial receipt is implied. Human review still must detect misclassified or disguised charges before publication.



## F09 — 26 October 2026



The founder's next “CONTINUE NEXT BASE ON SRS” authorizes photo intake/quarantine as the next bounded part of SRS sequence step 4. See `F09_PHOTO_QUARANTINE.md`; this does not complete the full media stage.



44. **Quarantine is not clean:** Pillow 13.0.0 is pinned for content inspection, structural verification and full bounded decoding of JPEG/PNG/WebP. Accepted originals remain quarantined, with no raw-file, staff, public, thumbnail or signed-URL access. Production scanning, durable processing, metadata-stripped derivatives and object storage are separate requirements, not silently substituted by local validation.

45. **Bounded intake:** Ten MiB compressed, 24 million pixels, 12,000 pixels per side, single-frame only, twelve current photos per property. Prototype lifetime/owner retention limits and durable attempt quotas also count removed files. A raw binary endpoint avoids multipart overhead, with an exact path/media-type exception to existing middleware; JSON routes remain bounded at 16 KiB. Authorization and quotas precede reading; authorization/state are rechecked after streaming. Two intake slots per process bound concurrent memory/decoder work.

46. **Ownership and recoverability:** UUID retry keys and content digests prevent uncertain retries from duplicating or overwriting originals. User → property locks serialize capacity and retention checks. Removal is versioned and does not claim erasure; archive/closure withdraw records in the same transaction. Minimal events omit filenames/content. Quarantine uses exclusive UUID files outside public roots; failed writes/transactions remove their own created files. Crash-orphan reconciliation, actual retention/deletion and isolated scan jobs remain follow-up work. Test storage is temporary and separate from development originals.



## F10 — 26 October 2026



The founder requested an F01–F09 audit/fixes for network/power interruption, password eye controls and the next bounded SRS batch. Scope: `F10_RECOVERY_AND_MEDIA.md`.



47. **Evidence and local recovery:** Preserve source/config/database snapshots, check current durability/schema/lifecycle/file integrity, original heap/index structures and offline checksums, and exercise restoration into a fresh guarded disposable database. Never overwrite an existing DB or print credentials/rows. These checks cover the current local state and cannot prove absence of historical compromise. Local source/database snapshots do not replace managed media or encrypted off-device recovery arrangements.

48. **Ambiguous commits and configuration writes:** `.env` replacement is now fsynced/atomic, with existing secrets retained on failed writes and no invented replacement credentials for existing clusters. Once an upload/derivative commit is attempted, an error may mean the acknowledgement was lost. Preserve possibly committed files, then rely on idempotent retry, lease state and read-only reconciliation. Clean files only when rollback/non-acceptance is known. Both committed-but-unacknowledged paths have regressions.

49. **Durable private processing:** One job per selected photo, enqueued/backfilled transactionally. Three-minute leases, SKIP LOCKED claims, finite attempts/backoff, explicit eligible owner retry and stale-token rejection. Current owner/roles/property/photo eligibility is rechecked on completion and each preview request. Removal/archive/closure cancels leases atomically. Retained originals plus derivatives count toward the existing byte cap; derivative digests are verified before serving. No processing outcome grants verification/publication.

50. **Scanner and decoder boundaries:** Only explicit loopback ClamAV INSTREAM is supported; default unconfigured fails closed. Capture scanner version but require future operator arrangements for actual provisioning/signature maintenance. Exact original digest/size is checked, then scanned bytes enter a timed conversion child with DB/OTP/MFA environment secrets removed. New-canvas WebP derivatives strip metadata and stay private. A separate process is not a production OS sandbox. Test scanner emulators are confined to test tooling/guarded test DBs and never constitute actual malware scanning.

51. **Password visibility and reproducible frontend tools:** Shared accessible eye controls preserve password fields/values/autocomplete, start hidden and hide on blur/page/tab hiding; reset fields reveal independently. No reveal preference is persisted. Repair the Node lock/tree with project-local pinned npm 11.21.1 and three documented plugin peer overrides retaining supported ESLint 10.13.0. Do not install global tools, disable lint/security checks or use blanket legacy-peer-deps. The Next/React application runtime pins remain unchanged.



## F11 — 26 October 2026



The founder's subsequent “CONTINUE NEXT BASE ON SRS” authorizes local media-inclusive recovery only. The replacement working instructions reaffirm this scope. See `F11_MEDIA_RECOVERY.md`.



52. **A consistent database/media recovery point:** Stop preview processes, hold SHARE locks on known tables and export one repeatable-read PostgreSQL snapshot to pg_dump. Record references from that same view and compare actual restored database row fingerprints and media references. Originals/derivatives remain immutable; recheck media inventory through the drill. This is a manual guarded local procedure, not a claim of automated off-device backup or achieved production RPO/RTO.

53. **Preserve bytes without promoting state:** Include retained removed/withdrawn originals/derivatives and bounded canonical UUID orphan files, including empty crash fragments. Restore only into fresh ignored drill storage and a freshly created identity-guarded disposable database; never overwrite live files, reselect removed photos, bypass scanning or run a worker against restored data. Unknown/linked/excessive or changed/missing referenced files fail closed. No original/staff/public-serving route is added.

54. **Completion and untrusted archives:** Fsync required artifacts and atomically write a final fixed-artifact SHA-256 catalog after a successful restoration exercise. Reject incomplete catalogs and corrupted artifacts. Offline verification never loads configuration or opens a DB connection, and makes no new database-restoration claim. Media extraction rejects traversal, duplicate/extra members, links, compression, ZIP64/comments, excessive ZIP central-directory allocation and JSON/file/byte limits. Hashes detect corruption, not an attacker replacing the whole unsigned snapshot. Copies remain private, ignored, same-device and unencrypted; approved retention and encrypted off-device arrangements are still required before real data.



## Post-F11 maintenance — 27 October 2026



55. **Existing-session login guidance:** The founder's screenshot showed the deliberate authenticated-session 409 guard, not a checked-password failure. Preserve that backend guard. Login/registration checks the current session and offers explicit full-navigation account access or CSRF-protected sign-out; handle a session created in another tab after initial loading. Never silently discard/switch an existing session, expose credential values, or reset a password to resolve this UI problem. This is maintenance within existing accounts, not F12 authorization. The attached SRS has the same core requirements as the saved v4.0 baseline; distinguish local prototype batch completion from full M1/M2/M3 implementation.



56. **Mail visibility without real delivery or a token endpoint:** The founder's missing-mail screenshot came from the synthetic filesystem sink, which excludes Gmail. Keep generic challenge acknowledgements and backend eligibility rules. Explain the restriction and provide local instructions plus a guarded filesystem-only helper that validates date/purpose/recipient/exact loopback link and opens it without printing the bearer. No online inbox, automatic verification, live provider or credential reset is introduced.

57. **Installable shell, live private functions:** The founder explicitly prioritized Android/iPhone PWA installation from SRS section 32 ahead of other M2 work. Use native Next manifest metadata/icons, memory-only deferred prompts and platform instructions. A network-only worker supplies a generic offline 503 screen; never persist private pages/APIs/photos/tokens, replay mutations or clear unrelated caches. Actual Chromium inspection uses an isolated temporary normal profile; incognito disallows installation and synthetic prompt tests do not prove physical installation. Keep laptop loopback limits and existing security configuration; both-platform phone access through trusted HTTPS remains separately scoped. See `PWA_AND_LOCAL_MAIL.md`.





## F12 — 27 October 2026



58. **Availability before publication:** The founder's latest “CONTINUE NEXT BASE ON SRS” authorizes the next bounded local batch: private owner availability declarations from SRS sections 15–17, a prerequisite of sequence step 5. Evidence procedures, approved geography and scanner operation remain unresolved, so no review approval, public inventory or bypass is inferred. Incomplete costs can coexist with an availability declaration but cannot become complete through it.

59. **Version-bound declarations and expiry:** A separate declaration/version and minimal event stream bind the exact property/offer versions. Available declarations receive a persisted seven-day deadline by default (server configuration 1–30 days). Every read evaluates expiry and version changes; reads never renew, and policy changes never rewrite existing deadlines. Nonavailable states never resurrect automatically. Freshness is only one prerequisite, not a public-eligibility result.

60. **Transactions and uncertain writes:** Existing owner/role/session/CSRF/quota checks and user → property → offer → declaration locks serialize writes and lifecycle changes. Expected versions reject stale/replayed writes instead of silently extending a deadline. Reload after a lost acknowledgement; do not automatically retry or queue mutations. Archive/closure withdraw existing declarations and append audit events atomically. The owner screen retains no private data in browser storage and clears stale status on failed writes. Reminder delivery remains deferred. See `F12_RENTAL_AVAILABILITY.md`.



## F13 — 27 October 2026



61. **Preliminary submission versus publication:** The founder's next continuation authorizes the owner review checklist/request foundation. Require existing basic property fields, saved rental offer/date, complete backend cost disclosures and fresh availability to request preliminary review. Photos/contact checks and all unresolved coverage, amenities/preferences, evidence, visit and administrator checks remain independent publication gates. No preliminary request or processed photo can grant approval. Staff queues/decisions and evidence access remain later work.

62. **Exact context with minimal retention:** Bind requests to property, offer and availability versions; owner lifecycle/contact confirmation timestamps; selected photo and processing versions/digests. A deterministic SHA-256 marker checks optimistic concurrency; it is not an authentication secret. Store identifiers, versions, hash and times with minimal events, never copied address/evidence content. Reads recompute effective status, including time-based availability eligibility. A stored submitted state alone is never proof of a current request. This is not an immutable copy of old listing content; future approvals need their own exact-content review contract.

63. **Explicit versioned actions:** One latest record per property, expected review version/context, existing ordinary-landlord owner/security/quota checks and consistent locks. Conflicting, duplicate or uncertain writes require reload. Withdrawal/resubmission are explicit; archive/closure archives requests and appends events atomically. The mobile owner screen keeps private state in memory and preserves network-only/no-store PWA behaviour. Stop after F13 verification/reporting; no staff access, real service/provider activation, publication or deployment. See `F13_OWNER_REVIEW.md`.



64. **Retained media history prevents revival:** A selected-photo set alone can return to its original value after upload/removal. Include bounded retained photo identity, version and state history in the request context as well as current processing records. No file is reselected or exposed. Future erasure must preserve a monotonic invalidation revision; it cannot simply discard the history boundary and revive an older request. This failure was found by real database/media recovery regression, fixed, and covered by API/browser tests.





## F14 - private amenities and sharing choices



65. **Owner answers before disclosure:** The next founder continuation authorizes structured amenities and explicit sharing choices under SRS 13, 19 and 20. Unknown is distinct from absent/refused; all three refusals are valid complete answers. No direct contact, address disclosure or enquiry workflow is introduced. Future disclosure must enforce current opt-in plus every SRS eligibility, participant, rate-limit and audit condition.

66. **Separate record, monotonic parent:** Preserve F07 creation hashes by using a separate one-per-property record. Each save checks both versions, increments the property and details versions and records minimal events atomically. Existing availability/review version binding therefore invalidates old declarations and requests, including after reversion. Missing rows stay unknown; archive retains choices read-only and closure does not erase them. See F14_AMENITIES_AND_PREFERENCES.md.





## F15 - preliminary administrator triage



67. **Limited administrator operational access:** The founder continuation authorizes a reference-only queue, structured current facts/checklists and correction requests under SRS 10 and 15-16. Explicit listing_review:triage permission belongs only to MFA-authenticated administrators; owner targets must be active ordinary landlords with submitted drafts. Exclude staff/founder/mixed accounts and self targets. No identity/contact/address, free text, photo metadata/bytes or evidence access is granted.

68. **Immutable corrections, explicit owner resubmission:** A unique per-submitted-version request links the original review event/context, actor, stable reason bits and timestamp. This is the action audit, not an approval or copied content snapshot. Recompute eligibility/deadlines before acting; uncertain/replayed/concurrent requests reload. Owner resubmission advances its review version and can reaffirm unchanged details; it never proves correction or approval. Previous feedback stays historical. Preserve parent lifecycle and exact media-history invalidation. See F15_PRELIMINARY_TRIAGE.md.





## F16 — provisional structured location



69. **Catalog is not coverage approval:** The next continuation implements SRS 12–13 geography with immutable, unseeded provisional hierarchy records. MFA privileged administrators manage catalog entries; no operation selects or approves real pilot coverage. Ordinary landlord reads/selects only; no anonymous catalog or expanded F15 triage access. Administrative subdivisions may be explicitly named or omitted.

70. **Private monotonic location choice:** Separate selection records preserve property creation retry digests. Every save, including unknown/same/reverted choices, increments parent and selection versions and writes a minimal event atomically. Exact address/public description remain distinct, coverage stays blocked, and preliminary review prerequisites remain unchanged. Future approved coverage needs its own decision/context contract. See F16_STRUCTURED_LOCATION.md.





## F17 — preliminary verification assignments



71. **Assign duties before findings:** The next continuation authorizes MFA administrator assignment to a separate active sole-role property verifier with completed MFA. Staff directory/queues expose references only. Acceptance/decline prepares future checks and never marks a visit, evidence, approval or publication complete. Existing owner/submission privacy scope is retained.

72. **Exact binding and safe lock order:** Bind each duty/event to the submitted review version/context; recompute currentness/deadlines and expected duty versions. Lock the eligible verifier before owner/property during assignment to avoid cycling against verifier responses. Owner withdrawal/archive/closure cancel active duties transactionally. Reassignment requires explicit cancellation or decline, not silent overwrite. Retain source events and invalidation boundaries through future erasure. See F17_VERIFICATION_ASSIGNMENTS.md.



73. **Explicit deadlines and compatible identity locks:** Preliminary duties require an aware future due date within availability expiry. Additive migration 0017 preserves earlier unknown deadlines as null/non-actionable. The initial cancellation/response race exposed audit foreign-key KEY SHARE conflict with user FOR UPDATE locks. Identity/eligible-verifier locks now use FOR NO KEY UPDATE, which still serializes identity/lifecycle mutations while allowing FK references; session/parent locks, fresh role/MFA checks and timeouts stay intact. Full security regression and lifecycle races are required before completion.





## F18 — preliminary submission rejection



74. **Handled requests stay handled:** MFA administrators may reject a current ready preliminary submission using an operational reason, not an evidence or fraud finding. Retain source and decision event links, increment review version and cancel active assignments atomically. Rejection persists through edits/expiry until explicit owner resubmission; preserve history and invalidation through future erasure. Existing triage privacy and quotas apply. See F18_PRELIMINARY_REJECTION.md.

75. **History-preserving migration:** Migration 0018 adds rejection without inferring outcomes for earlier rows. Its downgrade refuses nonempty rejection history rather than deleting decisions or reopening work. No approval/publication or new file/disclosure permission.



## F19 preparation - 28 October 2026



76. **Finite M1 planning target, not an invented SRS requirement:** In response to the founder's endpoint question, propose F19-F32 as 14 remaining bounded batches ending in the controlled rental/area-guide pilot. The original SRS did not prescribe a final F number. M2/M3 and optional assisted listing remain outside baseline M1 completion. See M1_LAUNCH_PLAN.md for requirements, operating gates and evidence; any needed change to the endpoint must be recorded and explained explicitly.

77. **Prepare rules before implementing them:** The founder's latest continuation follows the agreement to prepare F19 coverage/verification rules for review. Save a concrete decision sheet, do not select neighborhoods or infer evidence/access/retention approvals. F19_PILOT_AND_VERIFICATION_SCOPE.md remains a proposal; F01-F18 remain the completed software baseline. No evidence/staff-access expansion, policy/coverage implementation, scanner/provider activation or deployment is performed in this preparation step.

78. **First pilot choice and second-area recommendation:** The founder selected Dawaki and requested a suggestion for the second neighborhood. Recommend nearby Gwarinpa with a bounded initial service area, with the source and limits recorded in F19_PILOT_AND_VERIFICATION_SCOPE.md. Gwarinpa is not yet accepted; neither name approves operating boundaries, evidence procedures or publication. Record the choice in planning documents only; do not populate or approve the provisional catalog from this recommendation.



## F19 planning continuation - 29 October 2026



79. **Treat continuation as agreement on the planned pair, not every operating rule:** The founder continued after the recommendation and invitation to use Dawaki/Gwarinpa. Treat that as acceptance of the two names for planning; exact operational boundaries/categories, real evidence procedures and retention/access approvals remain open. Historical decision 78 records the prior recommendation state. No real coverage entries or approvals are created.

80. **Concrete contract before implementation:** Prepared F19_IMPLEMENTATION_CONTRACT.md specifying dedicated privileged MFA management, decision metadata/history, exact proposed transitions, safe owner feedback, version invalidation, preservation of handled preliminary work and required migration/security/recovery/browser checks. This makes the earlier proposal reviewable under the prior agreement to agree rules before coding. Preparation changes documentation only; no implemented F19 or runtime verification is claimed.



## F19 local implementation - 29 October 2026



81. **Scoped continuation authorizes software, not real operating approvals:** The founder's repeated continuation follows the concrete F19 implementation approval question. Implement the local registry, permissions, staff screen and owner readiness using synthetic tests. Dawaki/Gwarinpa remain a planning choice; no real areas or decisions are seeded. Evidence procedures, boundaries, retention/access arrangements, actual scanners/providers and deployment remain separately approved operating work.

82. **Retained revisions protect all later eligibility:** A singleton head and predecessor-linked decision revisions are serialized with a database-local transaction advisory lock (shared for readers/exclusive for writers). Writers never lock owners/verifiers. Currentness uses both revision and server time; reverting values advances revision. The preliminary review digest now includes pilot revision without reopening handled rejections/corrections/assignments. Downgrades refuse nonempty history and recovery validates the complete chain and structured place relationships. Digests detect inconsistencies; they are not a cryptographic attestation of operating decisions.

83. **Direct complete recording and explicit locality scope:** The reviewed proposal's transition table is refined to allow recording an already-approved operating decision as the first complete revision, using the same dedicated sole-role privileged MFA, reference/category/date/confirmation checks as replacements. A preliminary empty draft would add no independent approval. Localities are explicitly included or excluded; catalog labels do not prove official FCT boundaries. No policy reference or staff acknowledgement constitutes a passed property/identity/authority check. See F19_PILOT_DECISIONS.md for the implemented contract and actual tracker evidence.

84. **Explicit NULL rejection and UTC persistence:** PostgreSQL CHECK permits an unknown result, so later revisions explicitly require non-null predecessors and area dependencies explicitly require their parent fields. Service reads validate those dependencies independently; offset policy dates are normalized to UTC before persistence. Added real negative database cases, re-applied the unpublished F19 migration only after guarded test cleanup/verified empty development registry, and restarted verification on the corrected code.

85. **Report complete coverage across actual runs honestly:** The corrected application-code full regression had 638 passes and one outdated API-inventory expectation failure. Added only the three authorized paths and explicit method assertions; all six health/API rechecks passed. No application change followed that run. The final browser suite passed all 29 journeys; development recovery/offline integrity and normal preview checks passed with no normal pilot decisions. Report 639 successfully covered backend cases across the full and targeted runs, never claim a single 639-pass run. Stop at F19; actual operating approvals and later batches remain separately authorized.



## First F20 delivery — 29 October 2026



86. **Continue within F20 without declaring it finished:** The founder's next continuation authorizes local evidence-foundation work. Start with the access/retention contract and fail-closed status while real operating procedures remain unapproved. Record this delivery and all unfinished acceptance criteria in F20_EVIDENCE_FOUNDATION.md. F20 remains open and F21 cannot begin; F20-F32 remain thirteen unfinished batches with the same F32 proposed endpoint. No invented real policy duration, identity-document choice or legal basis is seeded.

87. **Metadata permission is separate from file authority:** Only a sole-role privileged administrator with current MFA can manage evidence policy metadata. Existing triage/assignment/catalog/pilot permissions do not expose documents. All policy states retain constant false intake/file-access flags. Owner status is ownership-checked and excludes internal procedures, retention values, actor identities and private address/contact data. Existing photo ownership and scanning boundaries remain intact.

88. **Version and retain the contract before building dependent access:** Serialize policy writers using a separate transaction advisory lock after actor identity; readers hold a shared lock, and no policy writer locks ordinary owners/verifiers/pilot records. Bound the complete chain to 1,000 revisions, preserve unknown values, validate all retained revisions and digest links, use explicit non-null predecessor constraints and UTC dates, and reject stale/expired writes after awaited reads. Downgrade refuses nonempty history; recovery checks source and restored policy chains. These hashes detect inconsistencies, not independent legal approval or a compromise-proof audit.

89. **Category-specific proposed rules do not execute retention:** Separate raw identity, property-specific letting authority, visit evidence and photo-review metadata, with internal procedure references, explicit reviewer choices and bounded access duration. Raw retention starts from collection, minimal outcome retention from outcome recording. No deletion jobs, access tickets, document intake, PDF validation, evidence scanner/derivatives or staff viewing have been added in this delivery; these are remaining F20 work, with real operation additionally gated by approved procedures.

90. **Private response headers need explicit route coverage:** The new browser flow caught an omitted no-referrer header on the F20 policy page. Added both F20 pages and the existing F19 pilot settings page to Next.js's explicit private-header list, keeping no-store/private, no-referrer and nosniff consistent. Retain the failed browser artifacts and require the rebuilt flow and pilot route to pass exact header checks; this finding does not establish a past disclosure or absence of historical compromise.



## Second F20 delivery — 29 October 2026



91. **Synthetic quarantine without live collection:** The founder continued after the verified policy-controls delivery. Implement owner identity/letting-authority document quarantine, content validation, selection withdrawal/history and media recovery. Normal intake and all file viewing remain disabled. The explicit synthetic switch requires test mode, the owned auth test URL and actual database/cluster/current schema plus a verified example-domain owner. Policy metadata alone cannot activate normal collection. No evidence-reader permission, scanner result, verification outcome or F21 work is introduced.

92. **Validate format without asserting safety:** Admit bounded images and strictly parsed unencrypted PDFs of 1–20 pages in a timed child with a restricted environment. Pin pypdf 6.21.2 based on its upstream release/parser contract. This is neither antivirus scanning nor PDF sanitization nor an approved production OS sandbox. Never serve originals; scanner/derivative processing and purpose-bound short-lived staff access remain unfinished F20 work. Do not choose actual identity-document types or legal/retention arrangements for the operator.

93. **Retained quota and binding boundaries:** Capture current review-content context/policy revision before reading the body and recheck after validation and file writes. Immutable request keys cannot change purpose/bytes/context or revive withdrawn work. Removed/withdrawn records count toward per-purpose/property/owner bounds; physical storage also counts crash orphans under a serialized storage lock. Archive/closure withdraw selections in the owner transaction. Preserve potentially committed originals when a commit receipt is uncertain; only definitely uncommitted newly created files may be removed.

94. **Recovery format extends without weakening old checks:** Media manifest version 2 adds evidence originals/orphans to the existing strict names/digest/byte/ZIP/drill boundaries. Version 1 remains accepted for its original media kinds; it cannot smuggle evidence members. Recovery checks retained event ownership/source policy and whole-media inventory even without a snapshot request. Rehearsals restore only into a fresh guarded disposable database and fresh private drill directory. Same-laptop copies remain private/unencrypted, not managed/off-device backup or proof against historical compromise.



## Third F20 delivery — 29 October 2026



95. **Scanning is a separate prerequisite, never access authority:** The founder continued after quarantine verification. Add durable exact-byte scans, bounded leases/retries, retained per-attempt receipts and cancellation with synthetic fixtures only in the owned auth-test harness. Recheck owner/selection/content/policy/collection deadlines before processing and after awaited writes; reject stale leases and preserve uncertain commits. Reuse the strict loopback ClamAV adapter without a fake application mode or real activation. No original/preview route, permission, finding or publication is added. Safe derivatives and dedicated temporary staff access remain unfinished F20 work; F21 does not begin and F32 remains the proposed pilot endpoint.



96. **Retain successful and interrupted scan evidence without granting readers:** One job per document and at most five separate attempt receipts survive retries, cancellation and database/media restoration. Expired leases terminate as interrupted; only the current lease can finish. Exact-byte scanner receipts require current selection/content/policy and collection deadlines, with a last check after awaited writes. Owner removal/archive/closure cancels transactionally while preserving prior receipts/originals; lost commit receipts do not repeat committed scans or delete possibly committed files. Reads recompute expiry without waiting for workers. All 131 targeted backend cases and 30 browser journeys passed; normal intake/readers remain disabled and safe derivatives/temporary staff access remain unfinished F20 work. See the tracker for failed preliminary evidence and final recovery/preview checks.



## Fourth F20 delivery — 29 October 2026



97. **Private preparation is separate from viewing authority:** The founder continued after verified scanning. Add image/PDF raster generations bound to exact successful scan receipts and current owner/document/policy/collection context. A three-attempt leased pipeline rechecks time after awaited writes and cancels with removal/archive/closure. Owner metadata can report prepared page counts while `preview_available` and staff file access remain false. No reader route/permission, verification finding, F21 work or real operation is introduced. Full F20 remains unfinished pending dedicated short-lived staff photo/evidence access, with the F32 proposed endpoint unchanged.

98. **Rasterize in memory, retain only audited private generations:** Pin pypdfium2 5.14.0 and reuse Pillow in a timed secret-free process; retain the distribution's upstream notices and treat production OS/resource isolation as unresolved operating work. Reject unsupported interactive/annotation/associated-file PDFs; generate fresh RGB WebP pages with no inherited metadata. Bound page count/dimensions/pixels/bytes and validate the exact uncompressed output bundle, frames, member names and hashes. A shared evidence-storage lock accounts for originals, retained page generations and physical orphans; owner recorded-byte limits include originals plus retained pages. Exclusive fsynced UUID files survive uncertain commits. Strict version 3 media recovery adds document derivatives while preserving v1/v2 verification and only fresh guarded restoration targets.



99. **Close this delivery on actual evidence, not the F20 label:** Final 98 database/API cases and 106 standalone cases (204 distinct targeted checks) and all 30 browser journeys passed. Retain the earlier PDF/fixture failures, stopped-database setup errors and interrupted run as separate evidence. Migration/drift, nonempty original/scan/render/page/orphan restoration, development snapshot/offline v1/v2/v3 compatibility and normal preview passed, with no normal intake/readers/scanner activation. Only the document-derivative delivery is complete; dedicated temporary staff photo/evidence access remains mandatory unfinished F20 work. The proposed endpoint remains F32, with actual operating/privacy/access/retention approvals and deployment still separate.



## Fifth F20 delivery — 29 October 2026



100. **Assignment acceptance is not file authority:** The founder continued with separate category-specific reviewer capabilities and an explicit short-lived grant for one prepared derivative. Only the guarded generated-fixture runtime can enable access; normal real collection/readers/scanner/providers stay disabled. Verifiers use their own accepted current duty; sole-role administrators only an accepted duty they assigned. Policy administrators and mixed roles do not inherit reader permissions. Recheck exact source/context, policy, collection/session/duty deadlines and retained source history; preserve verifier-before-owner lock ordering.

101. **Retain minimal, revocable access receipts without bearer links:** Bind grants to the exact session and immutable resource/context/version snapshot, cap duration and reads, commit hash-linked attempts before returning bounded inert WebP bytes, and retain all originals/generations/grants/audit through recovery. No original/PDF/public route, verification finding or publication result is added. Read/issuance quotas cannot prevent explicit revocation; reserve a final audit position for closure. Lost acknowledgements never justify a success claim, automated retry or deletion of possibly committed data. Revocation stops later reads and cannot recall received bytes or prevent screenshots. Normal operation and the F32 release gates remain separate.



102. **Close F20 local software on actual final evidence:** Final 113 backend regression cases, four additional owner-action cases, 64 standalone cases (181 distinct targeted checks across runs), all 30 browser journeys, migration/drift, nonempty source/grant/audit/media recovery, development snapshot `20261029T213644Z-b490d4d2`, offline compatibility and normal preview passed. Retain the fixture import failure and interrupted wrong-review-version run separately. F20 local software is complete; F21-F32 remain twelve planned batches. Normal real intake/readers/scanner/providers and operating approvals remain unavailable; no F21, publication or deployment is inferred.



103. **Establish explicit visit consent before independent findings:** The founder continued after F20. The first bounded F21 delivery records synthetic time proposals by the exact accepted MFA verifier and explicit ordinary-owner consent/decline/cancellation. Changed windows/duties/context need fresh consent; expiry is enforced on reads and lifecycle cancellation retains source/history transactionally. Consent never proves attendance, grants entry/photo/file/contact/address access or constitutes a passed check. Normal scheduling stays disabled behind a separate owned-auth-test-only switch. The split preserves all remaining F21 findings/evidence/review/compensation requirements and the F32 endpoint; no F22 or real fieldwork is authorized.



104. **Close only the verified consent delivery, retaining all F21 findings requirements:** Final 40 focused checks and unchanged cases from the earlier 86-case regression establish 91 distinct targeted backend cases across runs; all 30 browser journeys, migration/drift, frontend/code checks, retained visit/grant/media restoration, snapshot `20261030T003705Z-799a0026`, offline compatibility and normal preview passed. Consent expires independently of stored state and never proves attendance or a passed check. Preserve cancellation after ordinary visit-quota exhaustion or a disabled synthetic switch, immutable history through cancellation/closure and the refusal to downgrade retained data. All normal scheduling/collection/readers/scanner/providers remain disabled. F21 findings/evidence/corrections/admin review/compensation work remains unfinished, and the F32 endpoint is unchanged. No F22 or real operation/deployment is inferred.


105. **Keep preliminary findings independent from approved outcomes:** The founder continued after verified visit consent. The bounded second F21 delivery binds structured observations to each independent category, exact duty/review/policy and a recent same-session prepared-read receipt plus explicit attestation for source-backed observations. A read receipt is not proof of delivery or understanding. Submission preserves a draft and remains unreviewed; positive visit findings stay unavailable pending dedicated independent visit evidence. Normal operation remains disabled, F21 remains unfinished and F32 remains the endpoint. No F22 or real operation is authorized.

106. **Close only the verified preliminary-findings delivery:** 108 distinct targeted backend cases across focused/regression runs, all 30 browser journeys, migration/drift, frontend/code checks, nonempty finding/source/visit/grant/media restoration, snapshot `20261030T021601Z-8ef48b07`, offline compatibility and normal preview passed. Submitted observations remain unreviewed and cannot approve publication. Normal findings/scheduling/collection/readers/scanner/providers remain disabled. Retain the remaining independent-visit-evidence, administrator-review/correction/approved-outcome and compensation requirements inside F21; F32 stays the endpoint, with no F22 or real operation inferred.

107. **Require separate permission for independent visit photographs:** The founder continued after preliminary findings. Appointment consent is not photography consent. The bounded third F21 delivery adds exact-appointment/policy owner permission and independent verifier-only generated-image quarantine during the agreed window. Retain source/consent/photo histories, cancel selections transactionally and share retained/orphan storage quotas and recovery. Quarantine adds no scan, prepared reader, completed visit, positive finding or publication permission. Normal operation stays disabled; scanning/preparation/viewing, positive visit findings, administrator review/corrections and compensation remain unfinished F21 work. F32 is unchanged; no F22 or real operation is authorized.

108. **Close only the verified visit-photo quarantine delivery:** Final 113 targeted backend cases, all 31 browser journeys, migration/drift, code/frontend checks, nonempty consent/photo/orphan and legacy findings/grant/media recovery, snapshot `20261030T151921Z-4a4f68f6`, offline compatibility and normal preview passed. Photography permission remains separate from appointments. Unscanned visit originals grant no viewing, completed visit, passed check or publication. Normal modes/providers remain disabled; F21 scanning/preparation/viewing/positive findings, independent administrator review/corrections and compensation remain unfinished, with F32 unchanged.

109. **Process retained visit originals without extending collection consent:** The founder continued after verified quarantine. The fourth F21 delivery adds exact-source synthetic scan jobs and retained receipts with finite leases/retries and cancellation. Processing may continue after the visit window under unchanged appointment/photo permission, accepted duty/review/context, current policy and collection-based retention. Uploads remain window-bound; a scan grants no viewing, attendance, finding or publication. Normal modes/providers stay disabled; F21 safe preparation/readers/positive visit findings, independent administrator review/corrections and compensation remain unfinished. F32 is unchanged.

110. **Close only verified visit-photo scanning:** Final 72 targeted backend checks, all 31 browser journeys, migration/drift, frontend/code checks, nonempty scan/source/media restoration, snapshot `20261030T163654Z-e693c29c`, offline compatibility and normal preview passed. Retained scan receipts remain separate from file permission, attendance, findings and publication. Normal modes/providers remain disabled; F21 safe derivatives/viewing, positive visit findings, independent administrator review/corrections and compensation remain unfinished. F32 is unchanged. No F22 or real operation is inferred.

111. **Prepare visit photographs without granting viewing:** The founder continued after verified visit-photo scans. The fifth bounded F21 delivery binds private raster generations to exact successful scan receipts and original consent/duty/review/context/policy/collection retention. Use existing bounded isolated conversion and shared retained/orphan storage. Retain sealed generation history, uncertain-commit files and transactional quota-independent cancellation through recovery. Preparation never proves attendance, completes a check or grants file access. Dedicated viewing, positive visit findings, independent administrator review/corrections and compensation remain unfinished F21 work. Normal operation stays disabled; F32 remains the endpoint and no F22 is authorized.

112. **Close only verified visit-photo preparation:** 171 distinct targeted backend checks in one final run, all 31 browser journeys, migration/drift, frontend/code checks, nonempty new/legacy generation/source/media restoration, snapshot `20261030T194304Z-e9a5cd94`, offline compatibility and normal preview passed. Preparation remains distinct from viewing, attendance, findings and publication. Retain exact scan/source/policy/consent provenance, sealed history, uncertain files and cancellation. Normal operation stays disabled. F21 dedicated viewing/positive findings, independent administrator review/corrections and compensation remain unfinished; F32 is unchanged. No F22 or real operation is inferred.

113. **Keep visit-photo access separate from document access:** The founder continued after verified preparation. The sixth bounded F21 delivery adds separately permitted, actor/session-bound temporary grants to exact scanned and prepared visit photographs. Preserve current appointment/photo permission, duty/review/policy/retention bindings, source-before-grant lock order, audit-before-bytes, finite retained grants/read history and quota-independent transactional revocation. Use the guarded synthetic harness only; no originals or public/bearer reader. Viewing does not prove attendance, create a positive finding or approve publication. Normal modes/providers stay disabled; F21 findings, administrator review/corrections and compensation remain unfinished, with F32 unchanged.

114. **Founder delegates technical and design choices (1 November 2026):** The developer chooses technical and design options itself, in this order: security and privacy, user-friendliness, attracting users, scalability, then the founder's ability to earn. Each choice is explained in one or two plain sentences, recorded here, and stays within approved scope. This approves no new scope or SRS amendment. Stop and ask, in plain language with a recommendation, before spending money or choosing a paid service; pushing, deploying or public release; legal, privacy, pricing or fee decisions; collecting real user data or activating real providers; deleting data or destructive operations; changing the SRS or starting a new batch or phase.

115. **Repository setup choices (1 November 2026):** The default branch is `main`, the current convention. Media ignore rules are anchored to fixed folders because an unanchored `media/` rule could silently drop a future source folder of that name, and real media already lives under ignored `.local/`.

116. **Commit the register and status records as a second local commit (1 November 2026):** The founder's "one local commit" covered the baseline step, and leaving the SRS amendment register uncommitted risks losing the record that controls SRS changes. A local commit is reversible and sends nothing anywhere; no push.

117. **Two questions stay with the founder (1 November 2026):** Finishing the parked sixth F21 delivery and any F26, commute or fare reordering are not delegated by decision 114: the founder paused the first, and the second starts a new batch and may change the SRS. Both remain undecided.

118. **Finish sixth-delivery verification (1 November 2026):** The founder approved completing the parked delivery's checks. This resumes verification and any defect fixes it exposes, with no new F21 features.

119. **Move F26 ahead with M1 content only (1 November 2026):** The founder approved the recommendation: F26 follows the sixth delivery, ahead of remaining F21 and F22 work, using written transport and commuting notes (SRS section 22). Numeric commute times and fares stay in M2 and F32 is unchanged, so no SRS amendment is needed. This does not shorten the path to listings, which still need F21 and F22 under SRS section 15.

120. **Close only the verified visit-photo viewing delivery (1 November 2026):** 1013 backend tests in one full run, all 31 browser journeys, code and frontend checks, guarded development migration to 0030, snapshot `20261101T190301Z-9657d9d0` with fresh restoration, offline compatibility and normal preview passed. Viewing stays separate from attendance, findings and publication. Normal modes and providers stay disabled. F21 positive findings, administrator review and corrections, and compensation remain unfinished; F32 is unchanged.

121. **F26 design choices (1 November 2026):** Public pages show only notes inside the current approved pilot decision, so an unapproved area can never appear by accident. Past-deadline notes stay visible and labelled outdated, because hiding them would make gaps look like good news. Amenities and drainage use a 90-day review as a proposed operating default where the SRS sets none. Review and observation dates use Africa/Lagos, and reporters and reviewers hold separate sole-role permissions so nobody approves their own note. Reporter assignments are deferred: any reporter may submit for any catalog place, in guarded synthetic mode only, and assignments must exist before real collection.

122. **Close only the verified first F26 delivery (1 November 2026):** 1063 backend tests in one full run, all 32 browser journeys, code and frontend checks, guarded development migration to 0031, snapshot `20261101T220038Z-df3a55a7` with fresh restoration, offline compatibility and normal preview passed. Normal modes and providers stay disabled and public guides are empty because no pilot decision or real observation exists. F26 stays in progress pending reporter assignments, public corrections, and dispute and corroboration labels. F21 and F22 remain unfinished.

123. **Finish F26 with assignments, corrections and labels (1 November 2026):** The founder approved committing the first delivery locally and finishing F26. The second delivery follows `docs/F26_AREA_CORRECTIONS.md`. Dispute labels change only through an administrator's action, so one account cannot mark a public note by filing a request. Upholding a request may retract a note from public pages because personal details must not stay visible while a replacement is prepared. Corroboration is a reviewer's explicit judgement rather than a count, because two notes on one topic may not agree. No SRS amendment, F21, F22 or real collection.

124. **Close the verified second F26 delivery (2 November 2026):** 1088 backend tests in one full run, all 32 browser journeys, code and frontend checks, guarded development migration to 0032, snapshot `20261102T120440Z-541c468e` with fresh restoration (69 tables, 36 rows) and normal preview passed. F26's M1 local software scope is complete; real areas, reporters and review periods still need founder approval before any collection. Under the founder's 2 November instruction to keep going, the next batch is the remaining F21 work, starting with positive visit findings and independent administrator review, because SRS section 15 makes it a prerequisite for publishing any listing.

125. **Next batch: source-backed positive visit findings (2 November 2026):** Under the founder's instruction to keep going, the seventh F21 delivery follows `docs/F21_VISIT_FINDINGS.md`. A visit observation can be positive only when it names a visit photograph the verifier read in the same session within fifteen minutes, because a photograph from the verifier's own consented appointment is the first independent visit evidence the system holds. Visit photographs use their own grant reference, separate from document evidence, so the two kinds of source can never be confused. Findings stay unreviewed; administrator review and corrections come next, then compensation metadata.

126. **Close the verified seventh F21 delivery (2 November 2026):** 1096 backend tests in one full run, all 32 browser journeys, code and frontend checks, guarded development migration to 0033, snapshot `20261102T152028Z-df3975b9` with fresh restoration and normal preview passed. Positive visit findings now exist but stay unreviewed. The next batch is independent administrator review of submitted findings with correction requests, because no check can count as passed until someone other than the verifier approves it.

127. **Next batch: independent administrator review of findings (2 November 2026):** The eighth F21 delivery follows `docs/F21_FINDING_REVIEW.md`. Only the administrator who assigned the duty may accept a finding or return it with a structured reason, because SRS 15 separates the verifier who submits from the administrator who decides. Accepting a positive or conflicting finding requires the administrator's own recent read of the same source, so nobody approves evidence they have not seen. A check counts as passed only while its accepted finding stays current; publication still stays off.

128. **Close the verified eighth F21 delivery (3 November 2026):** 1105 backend tests in one full run, all 32 browser journeys, code and frontend checks, guarded development migration to 0034, snapshot `20261103T101923Z-3520bd77` with fresh restoration and normal preview passed. Two earlier full runs were interrupted (session restart, power outage); one unexplained failure in the interrupted run is recorded in the tracker. Administrators can now accept or return findings, and an accepted current positive finding counts as a passed check without publishing anything. The last F21 batch is compensation and payment-status metadata for verifiers.

129. **Next batch: verifier compensation and payment-status metadata (3 November 2026):** The ninth F21 delivery follows `docs/F21_COMPENSATION.md`, the last planned F21 batch, because SRS 29 requires assignments to record agreed compensation and payment status. Payment approval needs all four checks independently accepted under the duty, whatever the outcome, so pay never rewards a positive result or unreviewed work. Only metadata is stored: no money moves, no rates are set (a founder pricing decision) and nothing is published.

130. **Close the verified ninth F21 delivery and complete F21's M1 local scope (3 November 2026):** 1106 backend tests passed in the full run; 8 restore drills failed only on a stale table-count constant and passed after the fix in a separate rerun. All 32 browser journeys, code and frontend checks, migration to 0035, snapshot `20261103T124906Z-c0456e81` with fresh restoration and normal preview passed. The next batch is F22 approval, publication and expiry, because tenants still cannot see any listing and F21 was its last prerequisite batch. Later batches should favour the simplest design that keeps the same security boundaries, so the core marketplace (F22-F25) arrives sooner.

131. **F22 approval and publication, founder-approved plan (3 November 2026):** The founder approved the recommended F22 plan: two simpler deliveries, exact-version administrator approval with read-time eligibility first, then a minimal public listing page. Public pages show completed checks with month-level dates only (for example "Visit checked: Nov 2026"), to protect owner privacy while meeting SRS 15. Reminders may be built, but real email or SMS delivery still needs founder approval. Synthetic data only; no deployment.

132. **Close the verified first F22 delivery (3 November 2026):** 1122 backend tests passed in one full run; all 32 browser journeys passed on rerun after one unexplained first-run failure; code and frontend checks, migration to 0036, snapshot `20261103T155119Z-ca9d3762` with fresh restoration and normal preview passed. Next is the second F22 delivery, a minimal public listing page that shows only area, costs, approved photographs and month-level check dates, with eligibility enforced on every read. The availability/review-context coupling is recorded as a known limitation; fixing it is a small follow-up within F22 because it otherwise blocks real approvals after 7 days.

133. **Public listing page shows only structured fields (3 November 2026):** The second F22 delivery's public page shows the neighbourhood, structured property facts, amenities, the cost breakdown by charge category, approved photographs and the month each check was accepted. The owner's free text (label, descriptions, charge notes) stays private, because nobody has screened it and it could contain phone numbers or an exact address; a moderated public description can come later. Non-published listings return the same 404 as unknown ones, so a suspension is never revealed.

134. **Require answered listing details for publication and close the verified second F22 delivery (4 November 2026):** The founder approved blocking approval, and removing publication, while any amenity or sharing choice is unanswered, because SRS 15 requires approved listing details and F13 submission never checked them. All 1125 backend cases passed across two parts after three full runs were cut off by laptop or session restarts; all 32 browser journeys passed on the fourth run; snapshot `20261104T120938Z-410f0158` restored and the normal preview passed. Next best work is the bounded fix that separates availability reconfirmation from the reviewed content, because without it real approvals stall after seven days; then F23 search.

135. **Separate weekly availability from reviewed content (4 November 2026):** On the founder's instruction to take the best option, the next work is the F22 fix for the availability/review-context limitation rather than F23. Reconfirming or lapsed availability no longer invalidates a submitted request or the verifier's checks; submission and publication still require fresh availability, so the SRS 16-17 rules are unchanged. Without this fix every real listing would need checks redone whenever an owner missed a weekly confirmation before approval, which would stall the marketplace and waste verifier visits. Existing synthetic submitted requests need resubmission once because the fingerprint format changes. F23 search follows.

136. **Close the verified third F22 delivery and complete F22's M1 local scope (4 November 2026):** Every one of the 1124 backend cases passed across three parts and one rerun of 100 cases that had failed only because an earlier part-2 process was still running on the same test database; all 32 browser journeys passed first time; snapshot `20261104T172552Z-ba1a4d38` restored and the normal preview passed. Before every long run, check that no earlier test process is alive. Next is F23 search, because tenants still cannot find listings by area, budget or size, which is the core of the marketplace (SRS 18).

137. **Next batch: F23 rental search and saved listings (4 November 2026):** Under the standing instruction to continue, F23 follows `docs/F23_SEARCH.md`, because tenants cannot yet find listings by area, budget or size (SRS 18). Search reuses read-time eligibility and the backend cost calculation, so a result can never show a listing or price the detail page would not. An uncovered area returns an honest empty result instead of nearby substitutes. A bounded 500-candidate scan with a visible "results may be incomplete" flag is enough for the two-area pilot and keeps one source of truth; an indexed search table can come when volume needs it. Saved listings store only account, listing and time, and show nothing about a listing once it stops being published.

138. **Close the verified first F23 delivery (4 November 2026):** All 1129 backend cases passed in three parts with no failures; all 32 browser journeys passed first time; development migrated to 0037; snapshot `20261104T195012Z-ffc8ec7d` restored 74 tables and the normal preview passed. Tenants can now search checked rentals by area, budget and size and save them. The next best batch is F24 enquiries and controlled contact sharing, because a tenant who finds a rental still has no safe way to ask about it. F24 involves sharing contact details between real people, so its rules (what is shared, when, and owner choices) will be presented for founder approval before building.

139. **F24 enquiries and controlled phone contact, founder-approved (4 November 2026):** The founder approved the recommended rules in `docs/F24_ENQUIRIES.md`. Enquiry text blocks phone numbers, emails, handles and links, so contact details pass only through the opt-in reveal that SRS 19 requires. A phone-verified tenant may reveal an opted-in owner number for a currently published listing, logged, at most 10 listings a day; the owner can see who looked. Each side sees only a first name or "Owner". Notices stay in-app; real email or SMS needs a later founder decision because it costs money. Synthetic data only.

140. **Private GitHub backup (4 November 2026):** At the founder's request, the repository is backed up to the private GitHub repository `fidelisnguakaaga20/dwellground` so a laptop or disk failure cannot lose work. Before the first push, no configured secret was found in any tracked file or in history. `main` carries only verified deliveries; unverified work goes on a `wip/...` branch. Pushing is allowed only to this private backup; making it public, adding collaborators, deploying or connecting any service still needs founder approval. Local snapshots in `.local/` and logs in `.cache/` stay off GitHub because they are ignored.

141. **Close the verified first F24 delivery (5 November 2026):** All 1136 backend cases passed across runs (the 6 enquiry tests that missed their fixture in the three-part run passed on their own); all 32 browser journeys passed first time; development migrated to 0038; snapshot `20261104T234349Z-b8ace704` restored 77 tables and the normal preview passed. Tenants can now ask owners about a rental and, where the owner opted in, see their phone number. The next best batch is F25 viewing requests, because a tenant who has asked questions next wants to see the home. F25 releases exact addresses and arranges meetings between real people, so its rules will be presented for founder approval before building.

142. **F25 viewing requests with guarded address release (5 November 2026):** Asked to approve the recommended rules, the founder delegated them ("do what you think is the best option... as my consultant just do the best"). The rules are in `docs/F25_VIEWINGS.md`: phone-verified tenants request daylight quarter-hour slots 24 hours to 30 days ahead on published listings; the owner confirms, declines or suggests another time; either side can reschedule or cancel; outcomes are recorded after the time and never count as a rental. The exact address goes only to the tenant of a confirmed viewing, only if the owner opted in, only while the listing is published and until a day after the viewing, and every view is logged and shown to the owner. Limits: 3 upcoming viewings and 5 requests a day per tenant. Notices stay in-app; real email or SMS needs a later founder decision because it costs money. Synthetic data only.

143. **Close the verified first F25 delivery (5 November 2026):** All 1143 backend cases passed in three parts with no failures; all 32 browser journeys passed first time; development migrated to 0039; snapshot `20261105T144600Z-dcca3d26` restored 80 tables and the normal preview passed. Tenants can now arrange viewings and, where the owner opted in, see the exact address shortly before a confirmed viewing. The next best batch is F27 reports, outcomes and moderation, because people now meet in person and need a way to report problems; F26 is already complete. Its rules decide what users can report and what staff can see, so they will be presented briefly to the founder before building.

144. **F27 reports, rental outcomes and private feedback (5 November 2026):** The founder approved the recommended rules by saying "continue". The rules are in `docs/F27_REPORTS.md`: signed-in users report a listing or the other person in their own enquiry or viewing using the eight SRS 21 reasons; the reported person never sees the report or the reporter; reports never become public; a sole-role MFA administrator takes a case, may suspend the listing at once through the existing F22 suspension and resolves it. Rental outcomes are labelled by who reported them and whether an administrator reviewed them, and nothing else creates one. Viewing feedback is private to its author and administrators. Synthetic data only; no notifications are sent.

145. **Close the verified first F27 delivery (5 November 2026):** All 1149 backend cases passed in three parts with no failures; all 32 browser journeys passed first time; development migrated to 0040; snapshot `20261105T172710Z-892cfe47` restored 85 tables and the normal preview passed. Users can now report problems privately, administrators can suspend a listing at once, and rental outcomes and feedback are recorded without becoming public. The next best batch is F28 delivery and remaining staff operations, because reports, viewings and enquiries now need reliable reminders and notices. Its local software (a delivery outbox with retries and failure visibility using the existing local mail and SMS stand-ins) needs no money; choosing and activating a real email or SMS provider stays a founder decision.

146. **F28 notices, reminders and delivery visibility (5 November 2026):** The founder approved the recommended F28 plan and asked that every choice favour user-friendliness while keeping security, scalability, maintainability and SRS alignment. The rules are in `docs/F28_NOTICES.md`: events create in-app notices in the same transaction (a transactional outbox), email and SMS deliveries are queued separately with leases, five attempts and visible failures, notices carry only a fixed sentence and an in-app link, contact details are read at send time and never queued, email is on and SMS off by default, and suspension notices cannot be switched off. Delivery uses only the existing local test sinks; choosing and paying for a real provider stays a founder decision.

147. **Close the verified first F28 delivery (5 November 2026):** All 1153 backend cases passed in three parts with no failures; all 32 browser journeys passed first time; development migrated to 0041; snapshot `20261105T205627Z-006bdaef` restored 88 tables and the normal preview passed. People now get private in-app notices and reminders, with email and text deliveries that retry and show failures to administrators, using local test sinks only. The next best batch is the second F28 delivery, staff account administration and recovery with local stand-ins, because SRS F28 still needs least-privilege staff management before any real staff can operate the pilot. Real providers and real staff accounts still need founder approval.

148. **F28 second delivery: staff administration and recovery (5 November 2026):** Under the standing approval for in-SRS choices, the remaining F28 scope follows `docs/F28_STAFF_ADMIN.md` and the runbook `docs/STAFF_OPERATIONS.md`. Only a sole-role privileged administrator with MFA may invite, change the role of, suspend, reactivate or reset the authenticator of operational staff (administrator, property verifier, field reporter), never their own account. Privileged, founder-private and mixed-role accounts stay with the server-side provisioning script, so no in-app account can take over another privileged administrator or grant founder-private access (SRS 10). Invitees choose their own password during authenticator setup, so no administrator ever knows it; role changes wait until open work is reassigned; every action needs a reason and leaves an append-only history. Invitations go only to the local test mail folder.

149. **Close the verified second F28 delivery (6 November 2026):** All 1157 backend cases passed in three parts with no failures; all 32 browser journeys passed on the fourth run, after fixing a stale web build, a test selector and a real bug where the staff page stayed visible after sign-out; development migrated to 0042; snapshot `20261106T004821Z-4d96ede7` restored 89 tables and the normal preview passed. F28's M1 local scope is complete. The next best batch is F29 privacy requests, retention and account deletion, because closed accounts, reports, viewings and staff history now hold personal data that the SRS says must be exportable, correctable and deleted on schedule. Retention periods and what is kept after deletion are privacy and legal decisions, so they will be presented to the founder with a recommendation before building.

150. **F29 first delivery: data download, closure grace and anonymisation (6 November 2026):** The founder approved the proposed retention periods by saying "Continue". They are recorded in `docs/F29_PRIVACY.md` and kept in one place in code, labelled proposed until a Nigerian data-protection review (NDPA 2023) confirms them. This delivery adds a password-confirmed download of the person's own data (never reports about them or other people's contact details), a 30-day self-service reopening window after closure, anonymisation instead of row deletion after the window (most records are linked to other people's enquiries, viewings and reviews), and 12-month sign-in log retention, run by a guarded, idempotent retention job. Synthetic data only.

151. **Close the verified first F29 delivery (6 November 2026):** All 1162 backend cases passed in three parts with no failures (part 1 from the first run; parts 2 and 3 rerun after the founder paused the run overnight, with no code change in between); all 32 browser journeys passed first time; development migrated to 0043; the retention job's target check passed; snapshot `20261106T120004Z-8445834f` restored 89 tables/37 rows and the normal preview passed. The next best batch is the second F29 delivery: applying the already-approved proposed periods to unsubmitted drafts, rejected applications, listing history, raw evidence files, reports and payment records, because closed and old records otherwise keep personal data longer than the schedule says. It stays within the approved schedule, synthetic data only, and keeps any record another person or a review depends on as an anonymised minimal outcome.

152. **Second F29 delivery in two safe steps (6 November 2026):** The founder approved my recommendation ("go with your recommendations as my consultant"). Step 1 deletes bare drafts untouched for 12 months and clears private notes from reports closed for 2 years, keeping reason and outcome, and adds a count-only `--report` to the retention job. Drafts linked to anything beyond their owner's own private edits are held, never deleted; the link list is read from the schema so future tables are protected automatically, and the database's own foreign keys are the final guard. Step 2 (evidence and visit-photo files, listing history, rejected applications) waits until the founder has seen step 1, because it touches retained files and hash-linked history. Payment records need nothing yet. Synthetic data only; no schema change.

153. **Light image checks for upload child processes (6 November 2026):** During step 1 verification, the real-PDF admission test timed out twice (also when run alone). The timed child that inspects each uploaded document imported the whole web application and every database model just to use the image check, taking 6-12 seconds before any work on a busy laptop. The pure image check and its limits moved to `app/services/image_check.py` (standard library and Pillow only); `photo.py` still turns rejections into the same HTTP errors and the three child jobs import the light module. The 15-second safety limit is unchanged. This makes every document and photo check faster and keeps the limit meaningful.

154. **Close the verified first step of the second F29 delivery (6 November 2026):** All 1165 backend cases have a recorded pass with no failures (part 1 paused overnight at the founder's request and resumed with no code change; parts 2 and 3 in full), after the decision-153 fix for the one earlier timeout; all 32 browser journeys passed first time; development stays at migration 0043; snapshot `20261106T190241Z-22647917` restored 89 tables/37 rows and the normal preview passed. Stale bare drafts and the private notes of long-closed reports now follow the approved schedule. Step 2 (raw evidence and visit-photo files after 90 days, listing history after 2 years, rejected applications after 12 months) is presented to the founder before building, as decision 152 requires. It deletes retained files that the recovery checks currently treat as damage if missing, so it needs a small migration recording each scheduled deletion (what, when, which rule, the file's digest kept) that the recovery checks accept, while review outcomes and the hash-linked history stay intact.

155. **Second F29 delivery, step 2: scheduled file deletion and listing retirement (6 November 2026):** The founder approved step 2 ("approve step2"). Identity/authority document and visit-photo files (originals and safe pages) are deleted 90 days after the review decision, or sooner if the evidence policy they were collected under sets a shorter raw-file period; a policy never extends it. Linked stale drafts (12 months), rejected applications (12 months) and listings that ended 2 years ago are retired rather than deleted, because other people's enquiries, reports, outcomes and the review history depend on the row: the owner's own archive path closes them, then the title, description, address, charge conditions, message and feedback text, saved entries and every file are removed, and the decision is kept as the minimal outcome. Anything under an open report, a newer review in progress, a running job or a live staff viewing grant is held. Migration 0044 records every file deletion (path, size, digest, category, time) and every retirement; the deletion is committed before the file is removed, so recovery checks can tell a scheduled deletion from damage and refuse mismatched records, and downgrading is refused once records exist. Owners are not yet notified of retirement (a new notice kind needs a later change). Synthetic data only.

156. **Close the verified second step of the second F29 delivery (7 November 2026):** All 1168 backend cases have a recorded pass with no failures (part 1 paused overnight at the founder's request and resumed with no code change; parts 2 and 3 in full); all 32 browser journeys passed first time; development is at migration 0044; snapshot `20261107T072629Z-44f3c244` restored 91 tables/37 rows and the normal preview passed. F29's M1 local scope is complete apart from payment records, which do not exist yet, and backup expiry, which belongs to F30. The next batch is F30 production-readiness preparation, starting with its free local parts (a one-command release check, deployment and secrets design, monitoring, incident runbooks and an off-device restoration plan); any paid service, provider, CI minutes, deployment or public exposure is asked about first.

157. **F30 first delivery: operations check and readiness design (7 November 2026):** Following the founder's instruction to continue with the next recommendation, F30 starts with its free local parts. `scripts/ops_check.py` gives monitoring and failed-job alerts (SRS 40) without any provider: it counts waiting, overdue (30 minutes), stuck (15 minutes past the lease), blocked and recently failed (24 hours) work in all six queues, flags retention work already due two days ago and a newest sealed snapshot older than the 24-hour recovery point, optionally checks the API readiness endpoint, prints counts only and returns 0/1/2 for a scheduler. Counts only keeps personal data out of alert emails and monitoring services. `docs/F30_PRODUCTION_READINESS.md` proposes the pilot layout: one small encrypted server with automatic HTTPS, local PostgreSQL, private files on an encrypted volume served only through the API, an isolated scanner, separate migration/application/read-only database roles and nightly encrypted off-device backups at a second provider with monthly restore drills. It favours a simple, inexpensive layout that runs today's code over a larger managed platform, because the pilot is two areas and a small team. Indicative cost is about US$15-35 a month before SMS, to confirm with quotes. Nothing is bought, provisioned, connected or deployed; CI minutes, hosting, domain, providers and the legal review of breach notification are founder decisions. Only new files were added and no existing code changed, so this delivery is verified with targeted checks rather than a full-suite rerun; the next delivery (production settings that fail closed) changes core configuration and gets the full suite.

158. **F30 second delivery: one-command release check, verified with the full suite (7 November 2026):** `scripts/release_check.py` replaces the untracked helper scripts for release verification. It refuses to start on a dirty tree, while another of this project's own test runs is live, or without the project database, then runs Ruff, the tracked secret scan (`scripts/secret_scan.py`, setting names only), frontend lint/types/build, the backend suite in eleven resumable groups of eight files, all browser journeys and the count-only retention and operations reports. Every run is tied to one commit; `--resume` continues only the same commit, a skipped test or skipped step never counts as passed, logs are redacted of configured secrets, and the run fails if the tree or commit changes underneath it. Its first full run on commit `88028d7` passed everything: 1180 backend cases with no failures, errors or skips, all 32 browser journeys, clean Ruff, no secret in 507 tracked files or history, and zero retention/operations counts. This is also the full-suite verification of the first F30 delivery (decision 157). Two plan changes: production settings that fail closed move after the hosting and provider choices, because the current settings already refuse to run outside local test mode and the exact production values depend on those choices; and no CI workflow file is added, because pushing one to the private repository would switch it on and spend CI minutes, which is a founder decision. The next best local delivery is separate database roles and encrypted off-device backup tooling tested against a stand-in folder, then the full runbooks. Nothing is bought, connected, pushed or deployed.

159. **F30 third delivery: encrypted off-device backups (7 November 2026):** `scripts/offsite_backup.py` encrypts each sealed recovery snapshot (database dump, files, source, configuration and their digest catalog) for a separate backup provider, using only the existing `cryptography` dependency. It uses public-key encryption (X25519 with HKDF-SHA256 and AES-256-GCM in authenticated 1 MiB chunks with a final-chunk marker), so the server holds only the public key: it can make backups but cannot read them, and a stolen server or backup account does not expose old backups. The private key is protected by a passphrase of at least 12 characters and is kept by the founder off the server. Restoring refuses any changed, reordered, cut-off, extended or renamed copy, a wrong key or passphrase, and any digest mismatch, and keeps nothing from a refused restore; restored copies land in `.local/recovery` under a `restored-` name so they are never counted as fresh backups. `prune` keeps 35 days (the published rolling period, so erased data leaves backups) and always the newest copy, and deletes only with `--apply`. `ops_check.py --offsite FOLDER` raises attention when the newest encrypted copy is missing or older than 24 hours. The tool writes to a folder and uploads nothing; choosing the backup provider, generating the real key on the founder's own device and the nightly schedule are founder steps. Verified with targeted checks: 11 new backup cases, 2 new operations cases with the existing 5 and the 7 release-check cases (25 passed), plus a real round trip of the latest development snapshot through a stand-in folder (identical files, media drill passed). The change to existing code is limited to the operations check, so the full release check runs with the next delivery, separate database roles.

160. **F30 fourth delivery: separate database roles (7 November 2026):** The service no longer needs the schema owner's rights. `scripts/database_roles.py` defines three roles: the schema owner, used only by migrations (`DWELLGROUND_MIGRATION_DATABASE_URL`, which must name the same server and database as the service URL, so a stray setting cannot point migrations elsewhere); an application role that reads and writes rows but cannot create, alter, drop, index or truncate tables, create schemas, roles or databases, change the recorded migration version or read password hashes; and a read-only role for reports. Default privileges give tables from later migrations the same rights automatically. Passwords reach PostgreSQL only as SCRAM-SHA-256 verifiers computed locally, and a role that belongs to any unexpected group is refused. The browser journeys now run the API and worker as the auth test database's application role, so every journey proves the application works without owner rights; setup and cleanup keep the owner. That test role alone also reads server settings, because the synthetic test modes confirm their cluster by its data directory; the production application role does not get it. Locally the owner is still the superuser created by the cluster set-up and the development preview still connects as the owner; in production the owner is an ordinary non-superuser role, the service uses the application role, and `database_roles.py sql` prints the grants for the runbook. Using the read-only role for `ops_check.py` waits for the production settings delivery, because its local guard reads the data directory. Append-only history tables still accept updates from the application role; removing that right table by table is a later hardening. The full release check `20261107T121923Z-0ca096e2` on commit `0ca096e` passed every step (1216 backend cases, 32 browser journeys), which also covers the third delivery.

161. **F30 fifth delivery: incident runbooks, checked restore from a backup copy and the load-test plan (7 November 2026):** `docs/RUNBOOKS.md` gives step-by-step runbooks (notice, contain, fix, check, record) for the site, database, backups, jobs, scanner, retention, disk, data breach, exposed secrets, lost devices and bad releases, with a time budget against the 8-hour recovery target and an incident record. Writing the restore runbook showed that no tool restored the database from a decrypted off-device copy (`--verify-snapshot` restores media only), so `recovery_audit.py --restore-snapshot` was added: it checks every digest, restores into a newly created recovery database (never an existing one), compares table and row counts with the backup's own record (which must name the same dump), runs the history integrity checks, restores media into a fresh drill folder, checks every reference and prints counts and per-phase timings only. Without `--keep` it is a drill and removes the database; with `--keep` the database stays only if every check passed. The capture drill and this restore now share one guarded fresh-database helper. The database tool steps' time limit rose from 2 minutes to 2 hours, because a pilot-size restore would otherwise be cut off long before the 8-hour target. Switch-over (renaming databases, re-applying grants, moving media) stays a written manual step until the pilot server exists; the tools still accept only the local project cluster until the production-settings delivery. `docs/LOAD_TEST_PLAN.md` plans the SRS section 40 measurement for F31 with free tools (Locust, Lighthouse) on a synthetic 10,000-listing database; it measures nothing yet. Known gaps recorded in the runbooks: no guarded tool ends every session at once, and no tool re-encrypts the MFA key. The full release check `20261107T142835Z-f2b097c8` on commit `f2b097c` passed (1226 backend cases, 32 browser journeys) after resuming past one intermittent test-setup failure of unknown cause.

162. **F30 sixth delivery: sign everyone out, and change the MFA key without re-enrolment (7 November 2026):** The runbooks' two containment gaps are closed with free local tools. `scripts/end_sessions.py` counts active signed-in sessions and, with `--apply`, revokes them in one transaction (`--scope staff` for staff only), writing one existing `logout_all` audit entry per person; anonymous visitor sessions and expired sessions are left alone, and nothing else about an account changes. The MFA key change keeps every authenticator working: a new optional `DWELLGROUND_MFA_PREVIOUS_ENCRYPTION_KEY` is accepted for reading only (Fernet MultiFernet; new secrets always use the current key; the previous key must differ and needs a current one), and `scripts/rotate_mfa_key.py` runs `begin` (new key in ignored `backend/.env`, old kept as previous), `reencrypt` (rewrites every secret under the new key in one locked transaction, refusing and changing nothing if any secret is unreadable with both keys), `status` (counts only) and `finish` (removes the previous key only when every secret reads with the current key). Each step is safe to repeat and survives a crash between steps, because both keys stay readable until `finish`. Both tools accept only the project development database or, for tests, the guarded auth test database, print counts only and need no migration. The test helper for CSRF tokens now reports the status code, so the intermittent setup failure in decision 161 can be diagnosed if it recurs.

163. **Free live test path (7 November 2026, advice; the choice stays the founder's):** The founder has no hosting budget and expects a free hosting opportunity for a live test after the software is complete. Recommended order: first a free Cloudflare Quick Tunnel from this laptop (a real HTTPS address with no account, domain or card; it changes on every start, works only while the laptop runs, allows 200 requests in flight and has no uptime promise), then, if an always-on server is wanted, one Oracle Cloud Always Free virtual machine (reportedly reduced in 2026 to 2 processors and 12 GB; needs a card for identity checks, capacity is scarce, idle accounts can be reclaimed). Free app platforms that sleep, have no permanent disk or delete free databases after about 30 days do not fit private photos and evidence. A free live test uses synthetic or invited test accounts only, never real personal data, because free hosting gives no backups and the legal review is outstanding. So the production-settings work becomes host-agnostic: a live-test profile that refuses to start without an HTTPS origin, secure cookies and every required secret, with all synthetic switches and local mail/SMS sinks off. Exposing the app publicly remains a founder decision at the time.

164. **API keeps idle connections longer than the web proxy (7 November 2026):** The first full release check on commit `07fea8a` (run `20261107T180404Z-07fea8a1`) passed every backend case (1237) but 1 of 32 browser journeys failed: on the reporter assignments page two of four requests never reached the API, and the web server logged `socket hang up` (ECONNRESET) while proxying them. The API server closed idle connections after 5 seconds, the same idle time the web proxy uses, so the proxy could reuse a connection at the moment the API closed it. The API now runs with `--timeout-keep-alive 75` in the release/browser runner, the README command and the local preview, so the proxy always lets go first. This is the usual rule behind any proxy or tunnel, so the live-test profile keeps it. It may also explain the earlier intermittent early 500s in browser runs (F22), but that is not proven. The next full release check `20261107T195807Z-456a567f` on commit `456a567` passed every step (1237 backend cases, 32 browser journeys) with no proxy errors in the web log.

165. **F30 seventh delivery: a live-test settings profile that fails closed (7 November 2026):** A new `DWELLGROUND_ENVIRONMENT=live_test` refuses to start unless every safeguard is set, and lists every missing one at once without echoing values: secure (`__Host-`) cookies; allowed origins and the email-link origin that are the public HTTPS address only, never this machine; a database on this machine, in the separate `dwellground_live_test` database, reached as the application role rather than the schema owner; the phone-code and MFA keys; self sign-up off; and the API reference pages off. Every synthetic switch already refuses to run outside local tests. Three new settings serve it and keep their safe local defaults: `DWELLGROUND_SELF_REGISTRATION` (off means the sign-up request is refused with "Sign-up is by invitation during the live test"), `DWELLGROUND_API_DOCS` (off removes `/api/v1/docs` and `/api/v1/openapi.json`) and `DWELLGROUND_CLIENT_ADDRESS_HEADER` (`none` or `cf-connecting-ip`). Behind a Cloudflare tunnel every visitor reaches the API from this machine, so all testers would share one throttle and one person's wrong passwords could lock everyone out; with `cf-connecting-ip` the API reads Cloudflare's visitor address, only when the request comes from loopback and only if it is a single valid address, otherwise it keeps the direct address. The header is refused in development. Sign-up is by invitation because no email provider exists: emails still land in a folder on the server, so testers could not receive verification or reset links, and invited made-up accounts mean no real personal data is collected. Tools that work on the server (creating the live-test database and roles, invited tester accounts and resets, staff provisioning and the operations tools) still accept only the development and test databases and are the next delivery. Not proven until a real tunnel runs: that the web proxy passes Cloudflare's header through (if it does not, testers share one throttle, which is safe but stricter). Nothing is exposed; starting a tunnel or server remains a founder decision.

166. **F30 eighth delivery: live-test database and invited accounts (7 November 2026):** `scripts/live_test.py` prepares the live test on whichever machine runs it, using only this project's own database cluster. `setup` creates the separate `dwellground_live_test` database (never replacing one), migrates it as the schema owner, creates its own least-privilege role `dwellground_live_app` with the same grants as decision 160, and writes ignored `.local/live-test/live-test.env` with new phone-code and MFA keys separate from development, the live-test switches and separate local folders for mail, SMS, photos and evidence; rerunning keeps existing passwords and keys. `address URL` records the public HTTPS address (refusing HTTP, loopback, paths and credentials); `check` lists everything that would stop the live-test API from starting. `testers N` (1-50 at a time) creates verified tenant accounts `tester-NN@example.org` with generated passwords saved to ignored `.local/live-test/testers.txt`, never printed; `reset EMAIL` gives one tester a new password and ends their sessions (testers only); `staff` invites a staff member with the existing provisioning rules, saving the password and setup token to ignored files. Account steps connect as the schema owner and pass a new guard, `assert_owned_live_test_database`, sharing the development guard's project-cluster, schema and migration checks. The secret scan now also checks the live-test file's secrets. Made-up example.org addresses only, so no real personal data. Known limits: phone codes still land in the live-test SMS folder, so landlord steps that need phone verification require the founder to pass codes on; the live-test database is not yet in the recovery snapshots; starting the API, web app and workers with the live-test file is the next delivery. Nothing is exposed.

167. **F30 seventh and eighth deliveries verified (8 November 2026):** the full release check `20261107T225233Z-372e42e1` on commit `372e42e` passed every step: 1271 backend cases in 12 groups with no failures, errors or skips, all 32 browser journeys first time, Ruff, frontend lint/types/build, the secret scan (now including the live-test file) and retention/operations reports exit 0. Both deliveries move to main. Next: a launcher that starts the API, web app and workers with the live-test settings on this machine only, and the live-test database in recovery snapshots. Nothing is exposed.

168. **F30 ninth delivery: starting the live test on this machine (8 November 2026):** `scripts/live_test.py start | stop | status` (implemented in `scripts/live_servers.py`) runs the API, web app, media worker and notice worker with the live-test settings, listening only on 127.0.0.1 (web 3000, API 8000), so nothing is reachable from outside until the founder starts a tunnel. A new `DWELLGROUND_SETTINGS_FILE` makes a process read only the named settings file instead of `backend/.env`; the launcher removes every other `DWELLGROUND_` value from the servers' environment, so no development value or secret can fall through. Servers read `.local/live-test/runtime.env`, a copy without the schema owner's address, which stays with the account tools. Start refuses unless `check` passes, ports 3000/8000 are free (the development preview must be stopped) and the built web app sends `/api/v1` to 127.0.0.1:8000; the web build fixes that address at build time, which is why the live test reuses the preview ports instead of its own. It runs each worker's own check and the retention schedule once before starting. The API runs with `--no-proxy-headers`, so the visitor address comes only from `CF-Connecting-IP` through loopback (decision 165), never from `X-Forwarded-For`. Workers use a new `assert_owned_service_database`: development keeps the existing guard; live test requires the `dwellground_live_test` database on 127.0.0.1:15432 as a non-owner role, the matching current database and role, and the current schema. The application role cannot read the cluster's data directory, so the cluster itself is checked by `setup` as the owner. Stop ends only processes whose command line still matches what the tool started. Logs go to ignored `.local/live-test/logs/`. The live-test database in recovery snapshots is the next delivery. Verified: the full release check `20261108T113111Z-663e11e2` on commit `663e11e` passed every step (1278 backend cases in 12 groups with no failures or skips, all 32 browser journeys, Ruff, frontend, secret scan, reports exit 0).

169. **F30 tenth delivery: the live-test database in recovery snapshots (8 November 2026):** `recovery_audit.py --live-test` audits, and with `--backup-restore` snapshots, the separate live-test database instead of the development one; `live_test.py backup` runs that and prints only the snapshot name and counts. It connects as the schema owner from the live-test file and passes `assert_owned_live_test_database`; it uses the live-test media folders and keeps the live-test settings file as the snapshot's `configuration.env`, because its MFA and phone-code keys are needed to restore. Live-test snapshots go to ignored `.local/live-test/recovery/`, separate from development snapshots in `.local/recovery/`, so the development operations check never counts a live-test snapshot as its own backup. The sealed format and its file names are unchanged (the dump keeps the fixed name `development.dump`), and `audit.json` records `target: live_test`, so `--verify-snapshot` and `--restore-snapshot` accept either kind and restore into a fresh `dwellground_recovery_<hex>` database as before; `--live-test` is refused with them. `pg_dump`/`pg_amcheck` now name the target database instead of a fixed `dwellground_dev`. Known limits: `offsite_backup.py` still accepts only development snapshots, and `ops_check.py` has no live-test mode yet; both are the next delivery. Nothing is exposed. Verified: the full release check `20261108T143631Z-9b370a82` on commit `9b370a8` passed every step (1285 backend cases in 12 groups with no failures or skips, all 32 browser journeys, Ruff, frontend, secret scan, reports exit 0).

170. **F30 eleventh delivery: off-device copies of live-test snapshots and the live-test operations check (8 November 2026):** `offsite_backup.py seal` now accepts a sealed snapshot directly inside either `.local/recovery` or `.local/live-test/recovery`, and refuses a destination inside either one. The encrypted format is unchanged, so the kind of snapshot stays hidden in the copy; `restore` reads the decrypted `audit.json` and puts a live-test copy (`target: live_test`) back in `.local/live-test/recovery`, anything else in `.local/recovery`, still under a `restored-` name the operations check never counts. Each kind should have its own destination folder, because pruning keeps the newest copy per folder and the off-device age check reads one folder. `ops_check.py --live-test` checks the separate live-test database (connecting as the schema owner from the ignored live-test file, behind `assert_owned_live_test_database`; it never reads the development settings) and its own snapshots; `--test-database` is refused with it. `live_test.py health [--offsite FOLDER]` runs it with the API readiness check on loopback and returns its exit code (0 all well, 1 attention, 2 could not run). Counts only. Why: the live test needs the same 24-hour recovery point, off-device protection and alerts as the pilot, without mixing its data or backups with development. Nothing is exposed and nothing is uploaded. Verified: the full release check `20261108T173430Z-a56d10ef` on commit `a56d10e` passed every step (1292 backend cases in 12 groups with no failures or skips, all 32 browser journeys, Ruff, frontend, secret scan, reports exit 0).
