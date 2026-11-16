# M1 acceptance checklist (F31)

Status: **first draft on 10 November 2026** (F31 first delivery, decision 172). This maps the M1 requirements of `MASTER_SRS.md` v4.0 to what is built and how it is checked. It is the traceable checklist that the M1 plan row F31 asks for. It is not a launch approval: F32 still needs the founder decisions listed at the end.

## How to read it

| Status | Meaning |
|---|---|
| **Met** | Built, and an automated test or browser journey checks it. The evidence column names one. |
| **Met locally** | Built and tested with made-up data. It still needs a founder decision or real operating evidence before a real pilot. |
| **Partly** | Some of it is built; the gap is stated. |
| **Gap** | Required for M1 and not yet done. Each gap has a number in the defect list. |
| **Not built (by design)** | Belongs to an optional M1 module, M2 or later. Not needed for the rental pilot. |
| **Founder** | Cannot be settled by software. |

Test paths are under `backend/tests/` unless they start with `frontend/`. The full release check that covers this delivery is recorded in the progress tracker and decision 172.

## SRS 41 acceptance tests

| SRS 41 test | Required outcome | Status | Evidence |
|---|---|---|---|
| Unreviewed listing | Not publicly eligible | Met | `auth/test_public_listing.py` (unpublished listings give the same 404 as unknown ones); `auth/test_publication.py::test_exact_version_approval_and_read_time_eligibility` |
| Missing authority review | Publication blocked | Met | `auth/test_publication.py::test_unestablished_checks_block_approval` (each of identity, letting authority, photo/location and property visit must show an accepted current finding) |
| Unknown mandatory charge | Publication blocked | Met | `auth/test_review.py` (unknown details and costs keep the request not ready); approval needs a current ready request (F22) |
| Illustrative cost calculation | ₦2,350,000 | Met | `test_rental_costs.py` (the SRS 14 example, in integer kobo) |
| Material approved-listing edit | New review required | Met | `auth/test_publication.py::test_exact_version_approval_and_read_time_eligibility` (an edit removes the listing until it is approved again) |
| Expired availability | Search exclusion and blocked new contact/viewing actions | Met | `auth/test_public_listing.py` (stale availability hides the listing); `auth/test_enquiry.py::test_expired_availability_blocks_new_contact` and `auth/test_viewing.py::test_expired_availability_blocks_new_viewings` (added in F31) |
| Worker failure | Expiry still enforced | Met | `auth/test_availability.py` (expiry is computed when the record is read, with no job involved) |
| Suspended owner reconfirmation | Does not restore eligibility | Met | `auth/test_publication.py` (reconfirming availability never overrides suspension); `auth/test_lifecycle.py::test_suspend_reactivate_never_restores_old_sessions_or_tokens` |
| Cross-owner request | Unauthorized access denied | Met | `auth/test_availability.py`, `auth/test_evidence.py`, `auth/test_media.py` (another owner's records answer 404) |
| Guest response | No private contact, address or evidence | Met | `auth/test_public_listing.py` (public fields are an explicit allow-list) |
| Evidence link | Unauthorized access denied | Met | `auth/test_evidence_access.py`, `auth/test_evidence_access_boundaries.py` (only short-lived, session-bound grants read derivatives; originals are never served) |
| Paid service | Cannot change review result | Not built (by design) | The optional commercial experiment (SRS 8, 30, 31) is not built. Nothing in the app takes payment. |
| Staff self-assignment | Blocked | Met | `app/services/assignment.py` refuses the acting administrator as assignee; `auth/test_assignment.py::test_administrator_cannot_assign_self` (added in F31); the directory also hides the viewer (`test_directory_is_reference_only_excludes_unconfirmed_mixed_suspended_and_self`); field-reporter duties refuse the administrator too (`auth/test_area_work.py::test_only_administrators_assign_and_only_eligible_reporters_receive`) |
| Password reset | Existing sessions revoked | Met | `auth/test_recovery.py` |
| Duplicate payment event | No duplicate financial effect | Not built (by design) | No payments exist. Verifier compensation stores status only and moves no money (F21 ninth delivery). |
| Rental outcome | Self-reporting remains labelled | Met | `auth/test_report.py` (outcomes are labelled by source and lock after review) |
| Founder-private request | Ordinary admin access denied | Not built (by design) | The founder-private land workspace is an optional M2 module (SRS 28). |
| Missing observation | No fabricated value | Met | `auth/test_area_observation.py` (categories without an approved note show "Not assessed") |
| Unsupported commute estimate | Insufficient-data result | Not built (by design) | Commute estimates are M2 (SRS 24). M1 area guides hold written notes only (decision 119). |
| Account closure | Sessions revoked and offers withdrawn | Met | `auth/test_availability.py::test_archive_and_closure_withdraw_atomically`; `auth/test_evidence.py::test_archive_and_closure_withdraw_in_the_same_transaction`; `auth/test_lifecycle.py` |
| Backup exercise | Working restoration demonstrated | Met locally | Restore drills in `auth/test_evidence.py`, `auth/test_area_observation.py` and `auth/test_evidence_access_boundaries.py`; `scripts/recovery_audit.py --restore-snapshot` timed at 16 seconds (decision 161). An off-device backup provider is a founder step. |

## Requirements by SRS section

### 10 Users and permissions

| Requirement | Status | Evidence |
|---|---|---|
| Guest, tenant, landlord, field reporter, verifier, administrator and privileged administrator roles | Met | F03, F05, F17, F26, F28; `auth/test_assignment.py::test_other_roles_cannot_access_staff_assignments` |
| Public registration never grants privileged roles | Met | F03; the sign-up form rejects any field it does not expect, so a role cannot be sent (`app/schemas/auth.py`, `extra="forbid"`) |
| Paid status never changes staff permissions | Not built (by design) | No paid status exists |
| Every private-record operation checks the user's relationship to that record | Met | Object-level checks across services; cross-owner tests above |
| Ordinary administrators never inherit founder-private access | Not built (by design) | No founder-private capability exists (M2) |

### 11 Authentication and account security

| Requirement | Status | Evidence |
|---|---|---|
| Email/password sign-up, email verification, sign-in and sign-out | Met | F02, F03; `frontend/tests/e2e/auth.spec.ts` |
| Phone verification before enquiries, contact disclosure or viewing requests | Met locally | F04; `auth/test_enquiry.py::test_enquiries_need_a_confirmed_phone_and_a_published_listing`. No real SMS provider is connected (founder). |
| Password recovery, session revocation, sign out of all devices | Met | `auth/test_recovery.py`; sign out everywhere in `auth.spec.ts` |
| Staff MFA | Met | F05; staff permissions need an MFA session |
| Suspension and closure requests | Met | F06, F29; `auth/test_lifecycle.py` |
| Argon2id passwords; server sessions in Secure HttpOnly cookies; no credentials in browser storage | Met | F02; the live tunnel test showed a `__Host-` Secure HttpOnly cookie (decision 171) |
| Session lifetimes (24 h / 12 h, 30 d / 7 d, staff 12 h / 15 min), remember me off by default | Met | `auth/test_sessions.py` |
| Reset tokens hashed, single-use, 15 minutes, limited enumeration | Met | `auth/test_recovery.py` |
| OTP expiry and attempt limits; provider failure never marks a contact verified | Met | F04 tests |
| Google sign-in | Not built (by design) | Deferred to M2 by the SRS |

### 12 Geography and pilot coverage

| Requirement | Status | Evidence |
|---|---|---|
| Country, state/FCT, administrative unit, neighbourhood, estate/locality; public description; restricted exact address | Met | F16 |
| Two FCT pilot neighbourhoods | Founder | Dawaki and Gwarinpa agreed for planning; real boundaries and categories are not yet approved (F19) |
| Show which areas and information categories are supported | Met | F19, F26; `/areas` lists only approved pilot areas; unsupported search areas are never substituted (F23) |
| No public map pins or precise coordinates | Met | None are stored or shown publicly |

### 13 Properties and listings; 14 Exact move-in costs

| Requirement | Status | Evidence |
|---|---|---|
| Property/listing identity, location, accommodation, terms, charges, media, availability, review and contact groups | Met | F07, F08, F09, F12, F14, F16 |
| Self-contained, flat and house types | Met | F07 |
| Unknown kept distinct from no, zero and not applicable | Met | F08, F14 (`auth/test_review.py`) |
| Every charge records amount, currency, purpose, mandatory status, refundability, frequency, upfront amount and receiving party | Met | F08 |
| Agency charge zero for owner-direct listings | Met | F08 |
| Total = upfront rent + mandatory upfront charges + required refundable deposits; optional charges excluded; each amount once | Met | `test_rental_costs.py` |
| Unknown mandatory amounts block publication | Met | See SRS 41 above |
| Rent period, annual equivalent, upfront rent and move-in total kept separate | Met | F08; search results show each (F23) |

### 15 Verification; 16 State and versions; 17 Freshness

| Requirement | Status | Evidence |
|---|---|---|
| Phone, identity, authority, visit, photo/location and availability recorded independently | Met | F04, F12, F21 |
| Publication requires every SRS 15 prerequisite | Met locally | F22 `auth/test_publication.py`. The verification steps run only behind the guarded synthetic switch until the founder approves real procedures (F19, F20). |
| Verifier submits findings; an authorised administrator decides; landlords never approve their own listings | Met | F21, F22; `test_approval_capability_is_sole_role_administrator_only` |
| Public wording names completed checks and dates; "Verified" never implies title clearance | Met | F22 public page shows the month each check was accepted |
| No raw BVN or NIN collection | Met | Not collected |
| Separate moderation, availability and freshness; exact-version approval; material edits need a new review; reconfirming never overrides suspension or expired checks; owners mark rented or withdrawn immediately | Met | F12, F22 |
| Availability valid for 7 days; reminder about 48 hours before expiry | Met | F12, F28 |
| Identity/authority up to 180 days; visit up to 90 days | Met | F21 finding expiry |
| On expiry: search excludes, new contact and viewings blocked, owner prompted, history kept | Met | F12, F23, F24, F25, F28 |
| Expiry enforced when jobs fail | Met | Read-time eligibility (F22) |
| Old area information labelled outdated | Met | F26 |

### 18 Search; 19 Enquiries; 20 Viewings

| Requirement | Status | Evidence |
|---|---|---|
| Guest search with area, type, bedrooms, annual rent, move-in budget, furnishing and available-from filters | Met | F23 `auth/test_public_listing.py` |
| Results show rent period, move-in total, last confirmation and check summaries; only eligible listings | Met | F23 |
| Save and remove listings | Met | F23 |
| Honest empty results; no substituted areas | Met | F23 |
| Phone-verified tenants send free enquiries with a reply, timestamps, notices and open/closed status | Met | F24, F28 |
| No landlord contact in anonymous responses; phone disclosed only by opt-in, eligibility, rate limit and log | Met | F24 `test_contact_reveal_needs_opt_in_is_logged_and_capped` |
| Exact address restricted until viewing conditions are met | Met | F25 |
| Viewing states requested to no-show; propose, confirm, reschedule, decline, cancel; actors, times and notices; no requests for ineligible listings; viewing is not a reservation | Met | F25 `auth/test_viewing.py` |
| Verification visits kept separate from tenant viewings | Met | F21 and F25 use separate records |

### 21 Reports; 22 Area guides; 23 Provenance

| Requirement | Status | Evidence |
|---|---|---|
| The eight report reasons; private moderation cases; prompt suspension | Met | F27, F22 |
| Unreviewed allegations never public | Met | F27 |
| Outcomes labelled tenant-, owner-, both- or administratively confirmed; clicks or viewings never count as rentals | Met | F27 |
| Private 1-5 feedback; no public landlord ratings | Met | F27 |
| Reviewed observations on the nine M1 categories, with source, date, scope, method and review status | Met | F26 |
| Missing information labelled "Not assessed"; no flood-free or safety claims | Met | F26 |
| Separate source, method, review, corroboration, freshness and dispute concepts; history and correction trails; corrections reviewed before publication | Met | F26 second delivery |
| Coverage shows present, absent and outdated categories, never a score | Met | F26 |

### 29 Field operations

| Requirement | Status | Evidence |
|---|---|---|
| Assignments record task, property or area, person, checklist, due date, evidence, state, review result, compensation and payment status | Met | F17, F21, F26 |
| Field submissions never publish automatically; payment separate from approval | Met | F21 compensation; F22 approval |
| Operating procedures (consent, privacy, photos, corrections, reassignment, audits, support, incidents) | Partly | `docs/STAFF_OPERATIONS.md`, `docs/RUNBOOKS.md`. The founder still needs to approve the real verification and visit procedures (F19). |

### 32 User experience

| Requirement | Status | Evidence |
|---|---|---|
| Mobile-first, accessible, usable on average connections | Partly | Every page fits 360 px and passes automated WCAG 2.2 AA checks (`frontend/tests/e2e/accessibility.spec.ts`); speed on average connections is D5 |
| Navigation emphasising Home, Rent, Explore Areas, Saved and Account | Met | A bottom menu on every page (Home, Rent, Areas, Saved, Account; `frontend/src/components/main-nav.tsx`) and a Renting list on the account page, checked in `frontend/tests/e2e/auth.spec.ts` (D1, fixed in F31) |
| Tenant, owner, field staff and administrator journeys | Met locally | 32 browser journeys; the founder rehearsal is part of F31 |
| Loading, empty, validation, access-denied, offline and failure states | Met | Browser journeys; the network-only service worker shows a generic offline screen |
| Private data never cached offline | Met | `docs/PWA_AND_LOCAL_MAIL.md` |

### 35-38 Integrity, API, jobs and security

| Requirement | Status | Evidence |
|---|---|---|
| Keys, foreign keys, state constraints, UTC, integer kobo, explicit currency, version-aware updates | Met | Migrations 0001-0044 with drift checks |
| Unique email, phone ownership, roles, saved listing and current offer | Met | Database constraints with tests |
| Concurrency never approves an outdated version or duplicates an offer | Met | `test_concurrent_approvals_have_one_winner` and other concurrency tests |
| `/api/v1` prefix; public schemas exclude restricted fields; paginated collections | Met | Search pages hold 50 results (inside the SRS maximum of 100, documented in F23) |
| Durable jobs with retries, backoff, deduplication, recovery, visible failures and safe reprocessing | Met | F10, F28; `scripts/ops_check.py` counts failures |
| Provider failure never verifies, approves or records payment | Met | F04, F28 |
| HTTPS, secure cookies, SameSite, CSRF, validation, object-level checks, rate limits, staff MFA, restricted evidence, security logging | Met | F02-F05, F20; site-wide browser headers (decision 171) |
| Upload limits, content checks, quarantine, scanning, metadata removal, short-lived private access | Met locally | F09, F10, F20, F21. The real virus scanner is not configured (founder/operating step). |

### 39 Privacy; 40 Reliability, performance and accessibility

| Requirement | Status | Evidence |
|---|---|---|
| Legal entity, notice, terms, procedures, retention, providers and incident handling approved before real data | Founder | The retention periods are labelled proposed until a Nigerian data-protection (NDPA) review (F29) |
| Retention by record type; closure revokes, withdraws and anonymises; clean audit logs | Met | F29 `docs/F29_PRIVACY.md` |
| 360 px without horizontal scrolling | Met | `frontend/tests/e2e/accessibility.spec.ts` opens all 60 pages (135 visits across visitor, tenant, landlord and the four staff roles) at 360 px and fails on any page wider than the screen (D3, fixed in F31) |
| Main public page p75 LCP ≤ 2.5 s on a mobile profile | Met on the laptop | `frontend/tests/speed/page-speed.mjs` (decision 182), documented profile: Lighthouse's mobile Slow 4G with DevTools throttling (562.5 ms request latency, 1474.56 Kbps down, 675 Kbps up), 4x CPU slowdown, 360 x 800 at 2x, cold load each time (new browser context, cache off, no service worker), headless Edge, 10 loads per page, 20 made-up published listings. p75: home 2.10 s, search 2.26 s, listing page 2.10 s, areas 1.85 s, area guide 1.89 s. The listing page (5.30 s) and area guide (4.77 s) first missed and were fixed by drawing their public data on the server. Laptop figures with server and browser on one machine; re-measure on the real server (F32) |
| Search p95 < 800 ms; mutations p95 < 1 s; 10,000 listings; 50 reads/s and 5 writes/s for 15 minutes | Partly | D10 fixed. Laptop run (2 API processes, 100 listings, 11 requests/s for 15 minutes): 0 errors, search p95 402 ms, writes p95 0.85-1.24 s. The 50/5 per second rate and 10,000 listings are beyond this laptop (D11) and need the real-server measurement (`docs/F31_LOAD_TEST.md`) |
| Eligibility checked on every contact or viewing request | Met | F24, F25 |
| 99.5% availability; recovery point 24 h; recovery time 8 h | Founder | Needs real hosting; runbooks set an 8-hour restore budget (decision 161) |
| Backups, media recovery, monitoring, failed-job alerts, health checks and tested restoration | Met locally | F11, F30; off-device provider and alert channel are founder steps |
| Keyboard access, visible focus, labels, contrast, useful errors, not colour alone | Partly | Automated part met: the same journey runs axe WCAG 2.2 A/AA rules on every visit, with a broken-page control proving the checker works; it found and fixed one contrast failure (grey text on the off-white background). Automated rules catch only part of WCAG, so keyboard-only and screen-reader passes stay in the founder rehearsal (D4) |

## Defects and gaps found by this review

| # | Defect | Severity | Plan |
|---|---|---|---|
| D1 | No shared bottom menu; the tenant account page has no links to saved listings, enquiries, viewings or reports and still says "Property listings are not available yet" | High for usability | **Fixed** in the F31 first delivery |
| D2 | The SRS 41 rows for expired availability (contact, viewings) and staff self-assignment had no test aimed at them | Medium (behaviour was already correct) | **Fixed**: three tests added in the F31 first delivery |
| D3 | 360 px layout not checked on every page | Medium | **Fixed** in F31: every page checked at 360 px in a browser journey; none scrolls sideways |
| D4 | Accessibility not checked page by page | Medium | **Automated part fixed** in F31 (axe on every page; one contrast failure fixed). Manual keyboard and screen-reader pass remains in the founder rehearsal. Pages were checked in their empty, refused and not-found states; pages full of data are covered by the other journeys but not by axe yet |
| D5 | Performance and load not measured | Medium | **Measured on the laptop** in F31 (`scripts/load_test.py`, `docs/F31_LOAD_TEST.md`): the baseline found D10; after the fix, 15 minutes at 11 requests/s had no errors. Page loading (LCP) measured on 16 November 2026 (decision 182): every main public page meets 2.5 s at p75 on the documented mobile profile after the listing page and area guide were drawn on the server. Real SRS 40 numbers need a real server (D11) |
| D6 | Search scans at most 500 published listings per query | Medium | Replaced by D10: the indexed search table is now the next F31 delivery |
| D7 | No full script-source content policy (Next.js inline scripts need per-request nonces) | Low | **Fixed** on 16 November 2026 (decision 183): every page sends a fresh-nonce `script-src`/`style-src` policy from `frontend/src/proxy.ts`; the accessibility journey proves injected markup cannot run script and fails on any blocked script or style on all 139 checked views |
| D8 | Physical phone installation and a real secure origin not yet tested | Founder | Needs a live test (F32) |
| D9 | On this laptop, PostgreSQL sometimes takes more than 3 seconds to start a new connection (a checkpoint sync stall, or Windows error 487 retries), so a test's setup got a clean 503 three times on 10 November | Low (test environment only) | **Fixed for tests** (decision 172): the test harness waits up to 15 seconds; the application keeps 3 seconds. A real server needs its own measurement (D5). |
| D10 | Search re-runs the full publication check for every candidate on every request (about 60 ms and 100 queries each): one search takes about 6 s at 100 listings, and at 50 reads/s the API ran out of database connections. Staff check-finding actions take about 0.5 s each | High before any real pilot | **Fixed in code and verified** (12 November 2026, release check `20261111T233310Z-99905ff9`): checked public listing index (`docs/F31_PUBLIC_INDEX.md`, decision 177). Load test rerun on 12 November: one search about 0.05 s; 15 minutes at 11 requests/s with no errors. Staff action speed was not re-measured (staff actions are rare; seeding still took about 27 s per listing) |
| D11 | This laptop carries about 16-18 requests/s with 2 API processes (22-28 with 4), about a third of the SRS 40 rate of 50 reads/s and 5 writes/s; with server, database and generator on one Windows machine, each request costs about 1 ms per database send and 12 queries | Medium before a public pilot; a two-neighbourhood pilot needs far less | Measure on a 2 vCPU / 4 GB Linux server with 10,000 listings when the founder chooses hosting (F32). Candidate improvements are listed in `docs/F31_LOAD_TEST.md` if that misses the target |

## Founder decisions before a real pilot (F32)

- Approve the real pilot boundaries and information categories for Dawaki and Gwarinpa (F19).
- Approve the verification, visit, evidence-access and retention procedures (F19, F20, F29), after an NDPA legal review.
- Choose hosting, a backup provider, email and SMS providers and a virus scanner. Each one may cost money.
- Recruit and train real staff (verifiers, field reporters, administrators).
- Approve the privacy notice, terms and legal entity details.
- Decide when to release, and to whom.
