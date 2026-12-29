# DWELLGROUND

**Live site:** [www.dwellground.com](https://www.dwellground.com) | **Author:** [Nguakaaga Mvendaga](https://github.com/fidelisnguakaaga20)

**Overview:** Rent direct in Abuja with no agency fees. Renters browse rentals and explore neighborhoods; owners list a home and are contacted directly. Installable web app (PWA). Stack: Next.js (TypeScript) front end, Python / FastAPI back end, PostgreSQL.

Independent property and neighborhood-information project for Abuja/FCT.

**Current local status:** F01–F20 local software is verified within the documented synthetic-testing boundaries. The [first F21 visit-consent delivery](docs/F21_VISIT_CONSENT.md) is locally verified; The [second F21 preliminary-findings delivery](docs/F21_VERIFIER_FINDINGS.md) is also locally verified. The [third F21 visit-photo permission/quarantine delivery](docs/F21_VISIT_PHOTO_QUARANTINE.md) is also locally verified. The [fourth F21 retained visit-photo scanning delivery](docs/F21_VISIT_PHOTO_SCANNING.md) is locally verified. The [fifth F21 private visit-photo derivative delivery](docs/F21_VISIT_PHOTO_DERIVATIVES.md) is locally verified. F21 remains in progress pending dedicated authorized visit-evidence viewing and positive visit findings, independent administrator review/corrections/approved outcomes and compensation metadata. F21–F32 remain twelve unfinished batches, with the F32 pilot endpoint unchanged. Accounts, private rental drafts/costs/availability, preliminary review/assignments/rejection, provisional geography, private evidence preparation/access tests, recovery and network-only PWA support retain their documented limits. Normal scheduling/intake/readers and real scanner/email/SMS remain disabled; actual operating/privacy approvals are unresolved. Use synthetic details only. Physical-phone installation still needs a reachable secure origin; nothing has been deployed. See the [progress tracker](docs/progress_tracker.md) for actual checks.

Requirements: [SRS v4.0](docs/MASTER_SRS.md). Actual status and authorization: [progress tracker](docs/progress_tracker.md). Implementation choices: [decisions](docs/decisions.md).

## Prerequisites

- Python 3.14 and Node.js 24 (the verified runtime baseline).
- Installed PostgreSQL 18 binaries. On this Windows machine these are under `C:\Program Files\PostgreSQL\18\bin`.
- Public package-registry access for dependency installation.

The default Windows commands below run from `C:\Users\HP\Desktop\DWELLGROUND`. No global Python install or PowerShell activation change is needed.

## Install dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock -e "./backend[dev]"
npm.cmd --cache .cache/npm --prefix .cache/npm-tool install --no-save --package-lock=false --ignore-scripts npm@11.21.1
node .cache/npm-tool/node_modules/npm/bin/npm-cli.js --cache .cache/npm --prefix frontend ci
```

`frontend/package-lock.json` locks Node dependencies; `packageManager` pins npm 11.21.1. The project-local npm tool avoids changing system tools or other applications. npm 11.6.2 produced incomplete optional lock entries and incorrect inventory diagnostics in this audit; use the pinned local tool for installs/inventory. Normal `npm run` scripts can still use the existing system command. `backend/requirements.lock` records the verified Python environment. The Python lock is verified on Windows/Python 3.14; other platforms have not been verified. Generated data, dependency caches, and real local `.env` files are ignored.

Next 16.4.3 officially supports ESLint 10 while three bundled lint plugins have stale peer declarations. The three scoped `overrides` in package.json retain maintained ESLint 10.13.0 and all existing checks; no blanket legacy-peer-deps setting is used. See [Next documentation](https://nextjs.org/docs/app/api-reference/config/eslint) and [F10 design](docs/F10_RECOVERY_AND_MEDIA.md).

## Start the isolated development database

```powershell
.\.venv\Scripts\python.exe scripts/dev_database.py start
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
```

The helper uses installed PostgreSQL binaries to create a **separate** cluster under `.local/postgres/data`, bound to `127.0.0.1:15432`. It creates `dwellground_dev`, `dwellground_test`, and the separate `dwellground_auth_test`, and generates credentials in ignored `backend/.env`. Existing Windows services, port 5432, and other applications' databases are not used. F06 changed the project port from 55432 because Windows reserved it; existing local credentials and databases were preserved.

If binaries are elsewhere, add `--pg-bin 'path-to-postgresql-bin'`. If the local port is occupied or an existing `.env` points elsewhere, the helper refuses to overwrite or use that instance. It never deletes database data. Use its generated `.env` for this local workflow; `.env.example` is an alternative template for manual configuration.

The local role owns this development cluster. It is not a production credential or production privilege design.

## Run the application

Start the API in one terminal:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8100 --timeout-keep-alive 75
```

Start the frontend in another:

```powershell
npm.cmd --prefix frontend run dev
```

- Web shell: http://127.0.0.1:3000
- Register: http://127.0.0.1:3000/register
- Sign in: http://127.0.0.1:3000/login
- Own account: http://127.0.0.1:3000/account
- Verify email / request another link: http://127.0.0.1:3000/verify-email
- Request password reset: http://127.0.0.1:3000/forgot-password
- Verify synthetic phone: http://127.0.0.1:3000/verify-phone
- Invited staff authenticator setup: http://127.0.0.1:3000/staff-setup
- Own account security: http://127.0.0.1:3000/account/security
- Own closure request: http://127.0.0.1:3000/account/closure
- Administrator ordinary-account controls: http://127.0.0.1:3000/account/administration
- Enable landlord capability: http://127.0.0.1:3000/account/landlord
- Own private property drafts: http://127.0.0.1:3000/landlord/properties
- API documentation: http://127.0.0.1:8100/api/v1/docs
- Process liveness: http://127.0.0.1:8100/api/v1/health/live
- Database/migration readiness: http://127.0.0.1:8100/api/v1/health/ready

The frontend forwards `/api/v1/*` to the backend. Its optional server-only `BACKEND_ORIGIN` is documented in `frontend/.env.example`; it is not a browser secret.

Liveness succeeds without a database. Readiness returns 503 if the database is missing, unreachable, or not at the recorded Alembic head. Starting the API does not create tables or run migrations automatically. F02 adds account/session/rate/audit tables; F03 adds email/recovery challenges; F04 adds verified-phone ownership and phone challenges; F05 adds staff factors/invitations/backup codes and session-role snapshots; F06 adds lifecycle versions/events/closure requests; F07 adds landlord activations, physical-unit drafts and events; F08 adds private rental offers, itemized charges and offer events. F05 revokes older authenticated local sessions on migration: sign in again afterward.

## Account prototype

- Register a synthetic name and an `example.com` email with a 15–128-character password.
- Registration always returns a generic acknowledgement; duplicate emails do not overwrite credentials.
- Sign in, optionally select Remember Me, view your own profile, and sign out from this device or all devices.
- New accounts have only the tenant capability and start email/phone-unverified. Contact status changes only after explicit successful confirmation. Phone verification currently uses fictional numbers and local test codes only. No live email/SMS is sent.
- Staff requires a provisioned account and confirmed authenticator MFA. There is no public role-assignment or verification override.

The browser uses HttpOnly, SameSite=Lax cookies and session-bound CSRF headers. Login replaces/revokes the anonymous session; logout revokes the database session. No authentication token is stored in localStorage/sessionStorage. The API rechecks account state, role snapshots, expiry, revocation and staff MFA proof.

Password fields have an accessible eye button to show/hide that field without submitting the form or changing its value. Fields start hidden; window blur, tab hiding and leaving the page hide revealed values. Reset password and confirmation reveal independently. No reveal preference or password is stored in browser persistent storage.

For this **loopback HTTP prototype only**, cookies are non-Secure. `DWELLGROUND_AUTH_COOKIE_SECURE=true` requires explicit HTTPS origins and uses a `__Host-` cookie name. Do not expose the development configuration publicly. Production transport, proxy-aware throttling, retention/cleanup, live verification and staff operating/recovery procedures remain future work.

Auth APIs under `/api/v1/auth`: GET `csrf`, POST `register`, POST `login`, GET `me`, POST `logout`, POST `logout-all`, POST `email-verification/request`, POST `email-verification/confirm`, POST `password-reset/request`, POST `password-reset/confirm`. Mutations require an allowed Origin, application/json, and the CSRF token obtained using the same cookie session. The profile API is protected; initial account-page HTML is a shell with no profile data. All auth API responses are no-store.

F04 adds GET `phone-verification` (own status only), POST `phone-verification/request` and POST `phone-verification/confirm`. No public number lookup or SMS inbox API exists.

F05 adds POST `mfa/enrollment/start`, POST `mfa/enrollment/confirm`, GET `security` and GET `security/audit` under the same auth prefix. The audit requires an administrator role and MFA, excludes founder-private actors and is paginated (default 20, maximum 100). No staff-role grant or public staff-create endpoint exists.

Design and exact scope: [F02 authentication design](docs/F02_AUTH_DESIGN.md).

## Try local verification and recovery

Gmail/Outlook inboxes receive nothing in this prototype. Open **I can’t find the email — show me how** on the verification/recovery screen, or visit `/test-email-help`. For an eligible synthetic account's latest local message, run `.\.venv\Scripts\python.exe scripts/open_test_mail.py` in the project terminal and enter its email; add `--purpose reset` for recovery. The helper opens the link without printing it. See [local mail and phone installation](docs/PWA_AND_LOCAL_MAIL.md).

If login or registration shows **You’re already signed in**, choose **Continue to your account** to view the active account, or **Sign out to use another account**. Visiting `/account` also opens the current account. A remembered session may remain active after closing the browser; the server keeps the existing session until you explicitly sign out or it expires.

1. Register a synthetic account using `example.com`, `example.net`, or `example.org`. A verification message is written locally.
2. In File Explorer, open the workspace's `.local/mail` folder. Open the newest JSON message for your synthetic email and copy its `link` into the browser. Click **Confirm email**. The email is not marked verified simply by opening the link.
3. Sign in and check that the account says **Email verified · Phone unverified**. The verification page can request a replacement link; replacement invalidates the earlier verification link.
4. Sign out. On the login page choose **Forgot password?**, enter the synthetic account email, then open the latest `reset_password` message from `.local/mail`.
5. Choose and confirm a new password. A successful reset revokes all devices and outstanding challenges. Sign in normally with the new password. A `password_changed` test notification contains no password or bearer link.

Verification links last 24 hours; reset links last 15 minutes and can be used only once. Unknown or ineligible account requests receive the same acknowledgement; it does not guarantee delivery. Link tokens use URL fragments, are erased from the address bar after loading, and are kept only in page memory. Reloading after erasure requires reopening the original message link.

`DWELLGROUND_AUTH_LINK_ORIGIN` defaults to `http://127.0.0.1:3000` and must remain a loopback origin. `DWELLGROUND_LOCAL_MAILBOX` defaults to `.local/mail` and must remain inside a subdirectory of ignored `.local/` or `.cache/`. The sink has no SMTP settings or public mailbox endpoint and refuses real email domains. Only synthetic accounts on the three reserved domains receive links; other addresses do not receive local messages. Staff and disabled accounts cannot recover through these endpoints.

Local mailbox files contain test bearer links; anyone with filesystem access can read them. Do not commit or share them. Tests use temporary mailboxes and remove those messages afterward. Developer mailbox files remain until manually removed; there is no retention worker. Filesystem delivery is not atomic with PostgreSQL commits: an unsuccessful transaction may leave an unusable test message. Live delivery requires a later authorized provider/outbox/worker and privacy review. See [F03 design and limitations](docs/F03_AUTH_DESIGN.md).

## Try synthetic phone verification

1. Start the database and application with the commands above, apply migrations, register a synthetic account, and verify its email.
2. Sign in, open **Account → Verify your phone**, enter a fictional number such as **+447700900123**, and enter your current password.
3. Open the workspace's `.local/sms` folder in File Explorer. Read the newest JSON message for that synthetic number. Enter its eight-digit `code` on the verification page. Keep any leading zeros.
4. Confirm the code. The account now shows **Phone verified**, solely for this synthetic local workflow.

Only **+447700900000 through +447700900999** are accepted, using a documented fictional mobile range ([Ofcom guidance](https://www.ofcom.org.uk/phones-and-broadband/phone-numbers/numbers-for-drama)). This safeguards test data; DWELLGROUND remains an Abuja/FCT project. Real Nigerian numbers are deliberately rejected until a later live-delivery batch.

Codes expire after five minutes and allow five guesses. Failed guesses remain counted across app restarts. Wait sixty seconds before another request; a successfully issued replacement supersedes the earlier code. Confirmation must use the same signed-in browser session that requested it. If you sign out or your session expires, request a fresh code after signing in again. Only one account can own a verified number, and changing/reassigning verified numbers is not available yet.

The database helper generates `DWELLGROUND_PHONE_OTP_KEY` in ignored `backend/.env` and preserves it across starts. Do not print, commit or share it. It keys short-code verifiers stored in PostgreSQL; missing configuration disables code issue/confirmation. `DWELLGROUND_LOCAL_SMS_MAILBOX` defaults to `.local/sms` and must stay inside ignored workspace subdirectories. There is no SMS provider configuration or network delivery. Files contain test codes readable by anyone with filesystem access, and developer files have manual retention. As with local email, failed database commits may leave unusable test messages. See [F04 scope, controls and limitations](docs/F04_PHONE_DESIGN.md).

Phone verification here does not prove control of a real telephone, act as staff MFA, enable phone login/recovery, or grant any property/contact capabilities. Password reset invalidates pending phone codes; an already verified phone remains verified.

## Try local staff MFA

Start the database, apply migrations and start the app as above. Verify the provisioning target without creating an account:

```powershell
.\.venv\Scripts\python.exe scripts/provision_staff.py --check
```

To create a **new synthetic staff account**, run this interactively in your terminal:

```powershell
.\.venv\Scripts\python.exe scripts/provision_staff.py --email staff-demo@example.com --name "Synthetic Staff Member" --role administrator
```

The command requests a strong password twice with hidden input. It works only against the workspace-owned development cluster, refuses existing accounts, and never promotes a tenant account. It saves a 24-hour activation token in ignored `.local/staff-invites/`, without printing the password/token. It does not send email or create production staff. This is a trusted local-owner tool, not a production approval process.

1. Sign out in the browser, then open `/staff-setup`.
2. Enter the synthetic staff email/password and the `bootstrap_token` from its local invitation JSON.
3. Add the displayed setup key as a time-based account in an authenticator app, then enter its six-digit code. Setup lasts fifteen minutes and allows five failed confirmations. An unfinished setup does not sign you in.
4. Save the eight single-use backup codes shown after confirmation. They are displayed only once and are not retrievable through an API. Continue to your account, then open **Account security**.
5. After signing out, sign in using your staff email/password plus a fresh authenticator code, or one unused backup code in the staff-code field. A backup code cannot be reused. Wait for the next authenticator time step if the current code was just accepted for setup or login.

Staff sessions ignore Remember Me: they last at most twelve hours, with a fifteen-minute idle timeout. Current roles and MFA proof are rechecked on every request. Field/verifier/founder-only roles do not receive administrator audit access. Administrator and privileged-administrator roles do not automatically receive founder-private capability. The private investment workspace itself is not built.

The local database helper generates a separate `DWELLGROUND_MFA_ENCRYPTION_KEY` in ignored `.env`; protect it with the database and preserve it across restarts. It encrypts authenticator seeds stored in PostgreSQL. Losing/changing it without a recovery procedure prevents new staff authentication. Never share `.env`, setup keys, invitations or backup codes. These are local synthetic demonstrations, not an approved production key/identity/recovery arrangement.

Staff remains excluded from ordinary email/password/phone recovery, which must not bypass MFA. Factor replacement, new backup-code sets, privileged password recovery and staff-role/status/closure operations need separately authorized batches. An already confirmed authenticator cannot be overwritten through setup. For another local demo, create a new synthetic account rather than trying to promote or overwrite one. See [F05 security design and limitations](docs/F05_STAFF_SECURITY.md).

## Try ordinary-account suspension and closure

- Sign in as a synthetic ordinary account, choose **Request account closure**, enter the current password and type `CLOSE`. A successful request immediately closes access, signs out every device and consumes outstanding verification/reset/phone challenges. It records a pending privacy request; it does not erase data. There is no self-service reopening or administrator reopening of closed accounts.
- Provision a new synthetic administrator and complete its MFA setup using the instructions above. Open **Account security → Manage ordinary accounts**. Choose a bounded review reason, then **Suspend account** or **Reactivate account**. Suspension revokes sessions and pending challenges; reactivation requires a fresh login and fresh verification/reset requests. Verification flags already established are preserved.
- **View status history** shows minimal dated lifecycle events. Lists and histories are paginated. Updates use the displayed account version; stale changes return a conflict and require reloading the list.
- Administrators see only tenant/landlord accounts with no staff roles. Ordinary, field, verifier and founder-only accounts cannot use these controls. Staff accounts cannot be suspended or closed through this interface. No public role grants or privacy-fulfillment controls exist.

API additions under `/api/v1/auth`: POST `closure-request`, GET `admin/accounts`, POST `admin/accounts/{user_id}/status` and GET `admin/accounts/{user_id}/events`. Mutations reuse the existing Origin/JSON/CSRF requirements and durable quotas. See [F06 design and limitations](docs/F06_ACCOUNT_LIFECYCLE.md).

## Try landlord setup and private property drafts

1. Register with a synthetic `example.com` address and verify its local email link using the instructions above. Sign in and choose **Enable landlord capability** on your account.
2. Enter your current password and acknowledge that enabling landlord capability does not verify identity, ownership or letting authority. This keeps tenant capability, revokes other sessions/pending challenges and starts a fresh standard session. Phone verification and later publication checks remain separate.
3. Choose **New property draft**. Enter a synthetic label and any known details. Counts left blank remain unknown; zero is a distinct value. Use a fictional exact address. Area descriptions are draft text and do not establish approved pilot coverage.
4. Choose **Save private draft**. It appears in your own draft list. Open it again to edit; stale versions require **Reload selected draft**. Creation requests have retry protection so a repeated request does not create another record or overwrite later edits.
5. **Archive draft** keeps the private record and makes it read-only. Closing your account also archives remaining drafts in the closure transaction. Suspension blocks account access. Reactivation requires fresh login; no draft becomes public through these actions.

Property drafts are physical-unit records, separate from their rental offers. Open a saved draft and choose **Rental terms and costs** to prepare its private offer, **Rental availability** to record its status, or **Property photos** for quarantine intake and processing status. The real scanner is unconfigured, so normal photo processing remains blocked. Evidence review and publication are not available yet; preliminary owner requests remain private. The local cap is 100 total properties per owner, including archived records. Administrators/staff receive no bypass to another person's property or exact address. There is no public property-detail endpoint, role-transfer endpoint or hard-delete control.

API additions: POST `/api/v1/auth/landlord-enrollment`, GET/POST `/api/v1/landlord/properties`, GET/POST `/api/v1/landlord/properties/{property_id}`, POST `.../{property_id}/archive`, and GET `.../{property_id}/events`. Read and mutation responses are private/no-store; writes require allowed Origin, JSON and session-bound CSRF. See [F07 design and contract](docs/F07_PROPERTY_DRAFTS.md).

## Try private rental terms and move-in costs

1. In **My property drafts**, open a saved property and choose **Rental terms and costs**. Enter synthetic rent in naira (no commas, at most two decimal places), month/year period and required upfront periods. Available-from remains separate from cost completeness.
2. Complete each standard charge or choose **No charge** to explicitly record zero. Blank means unknown. Enter the full charge and the part due before move-in, mandatory/optional status, refundability/conditions, frequency and receiving party. Explain any later balance. A positive charge needs a real disclosure of the receiving party; replace the no-charge placeholder when entering a charge.
3. Declare whether other mandatory charges exist. Add individually named other charges if applicable; optional items must have **Mandatory charge** unchecked. Agency fees are fixed at zero for owner-direct offers and cannot be submitted as a charge category.
4. **Save rental terms** to see the backend-calculated breakdown. Required upfront rent, annual-equivalent rent and total mandatory move-in cash are separate. Refundable deposits are already included once in mandatory cash and shown separately; optional amounts are excluded.
5. Missing mandatory disclosures show **Not complete yet**, not a fabricated zero total. The breakdown uses the last saved version; save edits to update it. Conflicts/uncertain retries require **Reload saved costs** before another save. Only one current offer per property is allowed.

To reproduce the SRS's synthetic example: yearly rent ₦2,000,000 for one upfront period; refundable caution deposit ₦100,000 with conditions; service charge ₦200,000; agreement charge ₦50,000; estate/utility explicitly zero; no other mandatory charges. Set full/upfront amounts equal and fill mandatory metadata. The total is **₦2,350,000**, including the deposit once. These are illustrative amounts, not market quotations or platform service prices.

Archiving a property or closing its account archives the associated offer and withdraws its availability atomically. Archived property costs remain read-only for an otherwise active authorized owner. No separate offer reopening, administrator review/publication, payment receipt or public price display exists.

GET/POST `/api/v1/landlord/properties/{property_id}/rental-offer` read/save the current private offer. API money is integer kobo with explicit NGN; the UI converts decimal naira text exactly. Creation uses expected_version=0, replacement uses the current positive version, and terms/charges are replaced together. Unknown/other-owner targets return the same 404. See [F08 design and contract](docs/F08_RENTAL_COSTS.md).

## Try private rental availability

1. Open a saved property in **My property drafts**, save its **Rental terms and costs**, then choose **Rental availability**. Draft costs may still be incomplete; confirming availability never completes or approves them.
2. Choose **Confirm still available**, **Mark pending**, **Mark rented** or **Withdraw availability**. No property becomes public. Availability starts unknown until you make an explicit declaration.
3. Available confirmations expire after seven days by default; the screen shows the saved deadline. The backend checks expiry on every read without relying on a background job. `DWELLGROUND_RENTAL_AVAILABILITY_DAYS` can configure 1–30 days for future declarations; existing deadlines are not rewritten.
4. Editing saved property details or rental terms makes an earlier available confirmation ineffective. Review the changed details, choose **Reload availability**, and explicitly confirm again if appropriate. Rented/withdrawn declarations never become available through expiry or an edit.
5. After a conflict or interrupted response, choose **Reload availability** to read the actual saved outcome. Replaying an old version cannot renew a deadline. Archive/closure withdraws the declaration within the same database transaction; an archived property cannot be reconfirmed.

GET/POST `/api/v1/landlord/properties/{property_id}/availability` are private owner-only routes. Writes require CSRF, existing quotas and expected declaration/property/offer versions. Minimal audit events stay internal. Availability is separate from moderation and the available-from date; contact checks, evidence, visits, approved photos, complete costs and administrator review are still required before future publication. Reminder delivery is deferred. See [F12 scope and rules](docs/F12_RENTAL_AVAILABILITY.md).

## Try the owner review checklist

1. Open a saved property in **My property drafts** and choose **Review checklist**. It separates the requirements for a preliminary request from the checks still required before publication. The record stays private.
2. Complete the existing property type, bedrooms, bathrooms, furnishing, public area/description and private fictional address. Explicit zero rooms remains distinct from unknown. Save rental terms with an available-from date and complete cost disclosures, then confirm current availability after saving those details.
3. Reload the checklist and choose **Submit for preliminary review**. This records the exact current property, rental, availability, contact/lifecycle and selected-photo processing context. It is not a verification, staff decision or publication. Administrator triage supports limited structured checks and owner correction requests; evidence and publication decisions remain pending.
4. **Withdraw review request** returns it to a private draft. Edits, changed media/processing or contact/lifecycle state invalidate an earlier context; expired or nonavailable declarations prevent a current submission. Check the new details, reconfirm availability if needed, reload and explicitly resubmit.
5. A stale or lost response requires **Reload review checklist** before another action. Old versions cannot silently duplicate a request. Archive/closure archives the request in the same transaction; archived requests cannot reopen.

Photos are not a prerequisite for preliminary submission; they remain a separate publication gate. Unconfigured scanning, missing photograph approval, coverage selection, incomplete amenities/sharing answers, identity/authority reviews, visits and administrator approval remain visible blockers. Technical photo-processing records never imply photograph approval. No public or staff data access is added.

GET `.../{property_id}/review` returns the private checklist/status; POST `.../{property_id}/review/submit` and `.../{property_id}/review/withdraw` require the current review version/context plus the existing authentication, ownership, CSRF, Origin, body bounds and write quotas. Context digests are concurrency markers, not credentials. Old content is not copied into review history; minimal version/digest events remain internal. See [F13 contract and limits](docs/F13_OWNER_REVIEW.md).

## Try preliminary submission rejection

1. An existing MFA administrator opens **Account security → Preliminary listing triage**, reloads the queue and opens a current submitted candidate.
2. Select an **Operational reason** under **Reject preliminary request**, then click **Reject this preliminary request**. This closes the submission and cancels active assignments atomically. Private drafts and history are retained.
3. The owner opens the property's **Review checklist**, clicks **Reload review checklist** and reads the recorded reason. When the current checklist is ready, **Submit for preliminary review** creates a new request version. Earlier rejection stays labelled historical.
4. If a response is lost, reload the candidate queue and owner checklist to establish the actual outcome before another action. Rejection is not account suspension, verification or publication.

Scope and retention: [F18 preliminary rejection](docs/F18_PRELIMINARY_REJECTION.md).

## Try preliminary verification assignments

1. Two separate invited staff accounts complete authenticator setup: an administrator and a sole-role property verifier. No new development account or role is created automatically. Both open **Account security → Preliminary verification assignments** (`/account/verification-assignments`).
2. An ordinary landlord submits a current preliminary review request through the existing owner checklist. The administrator reloads assignments and opens the property reference under **Submitted candidates**.
3. Choose an eligible verifier reference and a future due date/time no later than availability expiry, then **Assign preliminary work**. The directory shows references only and excludes unconfirmed/suspended/mixed-role staff. An empty directory needs separate verifier setup first.
4. The verifier reloads their assigned work, opens the reference and accepts or declines with a capacity, conflict or scheduling reason. Acceptance arranges future work: findings have not started, no check has passed, and no evidence, exact address or contact access is granted.
5. An administrator explicitly cancels active work before reassigning it. Owner withdrawal/archive/closure cancels transactionally. Changes, correction feedback, resubmission, expiry or overdue work block old responses; reconfirming/reverting cannot revive an old duty. Unknown legacy deadlines remain non-actionable.
6. After an uncertain response, **Reload current assignment** checks what was recorded. Actions are never retried or queued automatically. All staff state is memory-only/no-store and protected by fresh role/MFA checks.

Scope and lock/retention rules: [F17 verification assignments](docs/F17_VERIFICATION_ASSIGNMENTS.md). Actual visits, findings, evidence procedures/access, compensation/payment arrangements, approved coverage, publication and deployment remain separately scoped.

## Try provisional property areas

1. An invited **privileged administrator**, after authenticator setup/sign-in, opens **Account security → Provisional location catalog** (`/account/geography`). Ordinary administrators cannot manage this catalog.
2. Add synthetic country, state/FCT/region, optional administrative unit, neighborhood and optional estate/locality entries. Browse a place to add its children. Use **Up one level** and page controls to navigate. Records are immutable; no real pilot neighborhoods are selected or approved by creating these entries.
3. An ordinary landlord opens **My property drafts → Open draft → Property area**. Browse to a neighborhood or estate/locality, choose **Select this area**, then **Save provisional area**. **Leave area unknown** explicitly clears the choice. An empty catalog needs privileged setup first; real locations are not seeded.
4. Saving invalidates old availability/review contexts, including when returning to an earlier choice. Recheck availability before preliminary submission. Existing free area descriptions and private exact addresses remain separate. Coverage stays unapproved and publication blocked.
5. After any uncertain/failed save, choose **Reload locations** to check the recorded result before trying again. Archived selections are read-only. No catalog/property data is cached for offline use.

Design and boundaries: [F16 structured location](docs/F16_STRUCTURED_LOCATION.md). Only local synthetic tests; no scanner/provider activation, evidence review, approved coverage, publication or deployment.

## Try preliminary administrator triage

1. Sign in as a synthetic administrator using the existing local staff MFA setup. Open **Account security → Preliminary listing triage**. Ordinary landlords, field staff and founder-private capability alone cannot use this screen.
2. The queue shows submitted candidates by reference, version and time. Choose **Open current checks**. A candidate may be stale or expired; it is never an eligibility or approval assertion. Only active ordinary landlords' submitted private drafts are in scope.
3. Check the whitelisted accommodation/rental numbers, exact backend cost totals, amenities/choices and static checklists. No owner contact/identity values, exact address, descriptions/labels, charge free text, photo metadata/bytes or evidence files are supplied. This is preliminary triage, not a complete listing or evidence review.
4. Select correction categories and choose **Request owner corrections**. A stale, handled or expired request cannot be acted on. A lost response requires **Reload current checks**; do not assume it failed or retry it silently.
5. The owner opens **Review checklist** to see the structured feedback. After checking the items and current prerequisites, the owner explicitly submits a new request. Reaffirming unchanged details is allowed; resubmission proves neither correction nor approval. Previous feedback remains historical. Archive/closure retains the records and removes staff access under the parent lifecycle.

GET `/api/v1/auth/admin/listing-reviews` is bounded to 20 candidates by default, maximum 100. GET `.../{property_id}` recomputes currentness/deadlines. POST `.../{property_id}/request-changes` checks MFA/capability/record scope, CSRF/Origin/body/quota and the exact current review version/context; its immutable audit row is unique per submitted version and links the original review event. There is no approval, publication, file/contact/address endpoint or live notification delivery in this batch. See [F15 scope and rules](docs/F15_PRELIMINARY_TRIAGE.md).

## Try amenities and sharing choices

Open **Amenities and sharing choices** from a saved draft or its review checklist. Record each amenity as unknown, present or absent, and each sharing choice as not decided, yes or no. Explicit no answers are complete; unknown answers remain incomplete. Saving these owner statements shares no contact/address and grants no verification or publication. Each save changes the property version: check the unit and explicitly reconfirm availability before resubmitting for review. An interrupted save requires reload to check its actual outcome. Archived choices are read-only. See [F14 scope and rules](docs/F14_AMENITIES_AND_PREFERENCES.md).

## Try private photo quarantine

1. Sign in as an ordinary synthetic landlord, open a saved property draft and choose **Property photos**. Use generated test images only, without real people, addresses or identity documents. A plain synthetic PNG for this local review is in ignored `.cache/manual-fixtures/synthetic-photo.png`.
2. Choose one JPEG, PNG or WebP and select **Upload to private quarantine**. Maximum 10 MiB, 24 million pixels and 12,000 pixels per side; animated images are rejected. Validation uses the content rather than filename/MIME claims. A lost response can be retried with the same selected file/key; choosing another file starts a new upload. Its durable job is enqueued in the same database transaction.
3. The screen shows format, dimensions, byte count and processing status. **The normal local preview has no configured scanner, so it cannot create image previews yet.** Once a separately provisioned project-owned scanner is configured and the worker succeeds, only a metadata-stripped private derivative is shown. Validation is not malware scanning; originals are never opened and no photo grants publication approval.
4. **Remove photo** removes it from the current draft selection, retains its private record/original, and frees one of the twelve current-photo slots. Stale changes need **Reload saved photos**. Archive/closure withdraw current photos transactionally; archived property records are read-only.

The prototype also allows 24 lifetime uploads per property, 240 MiB retained per owner and twelve upload attempts per owner per fifteen minutes. Removed originals and retained derivatives continue to count toward retention limits. Local originals are ignored under `.local/photo-quarantine/`; private derivatives use separate `.local/photo-derivatives/`. Neither is under frontend/public. UUID-only paths contain no names or addresses. No filename, EXIF, internal path or original URL appears in the metadata API. F09 adds photo/event tables; F10's explicit migration adds `media_jobs` and queues existing selected originals without marking them scanned.

GET `.../{property_id}/photos` returns owner-only bounded metadata/processing status. POST `.../{property_id}/photos/{request_id}/upload` uses a UUID retry key and raw `application/octet-stream`, with allowed Origin and session CSRF. Its stream is bounded after authorization; existing JSON routes retain their 16 KiB limit. POST `.../{property_id}/photos/{photo_id}/remove` accepts the photo version; POST `.../{property_id}/photos/{photo_id}/retry` accepts the processing-job version and permits only eligible blocked/failed jobs below the attempt cap. GET `.../{property_id}/photos/{photo_id}/preview` rechecks current owner/account/property/photo/job state and the derivative digest, returning no-store WebP only when ready. There is no original endpoint, public/staff bypass or scan override.

Start/check the local worker in a separate terminal:

```powershell
.\.venv\Scripts\python.exe scripts/media_worker.py --check
.\.venv\Scripts\python.exe scripts/media_worker.py
```

It guards the development DB identity/head, leases work for three minutes, processes one job at a time and reclaims expired leases after restart. Transient errors back off from 30 seconds to at most fifteen minutes; five attempts exhaust a job. Blocked jobs require explicit retry after the prerequisite is corrected. Retrying never bypasses scanning. Removal/archive/closure cancels work and invalidates stale results. A timed conversion child receives no DB/OTP/MFA environment secrets; this is not a production OS sandbox.

Default `DWELLGROUND_MEDIA_SCANNER=unconfigured` makes work fail closed. Do not point a scanner setting at another application's service. Actual project-owned ClamAV provisioning, signature maintenance, production worker isolation/hosting/alerts, object storage and approved retention remain follow-up arrangements. The laptop's installed Defender was unavailable during this audit; no antivirus configuration was changed. The synthetic scanner used by tests is not an application provider option and never establishes real malware scanning.

A host/process crash or uncertain commit can leave an inaccessible orphan file. Preserve potentially committed files; the audit detects missing/changed/orphan originals and derivatives. Never serve originals, delete unreviewed retained data or manually mark a record ready. See [F09 historical scope](docs/F09_PHOTO_QUARANTINE.md) and [F10 design](docs/F10_RECOVERY_AND_MEDIA.md).

## Local recovery audit and snapshots

Stop the project's API, web preview and media worker before making a quiescent snapshot, then run:

```powershell
.\.venv\Scripts\python.exe scripts/recovery_audit.py --backup-restore
```

To verify a completed F11 snapshot later without opening the database, pass its folder to `--verify-snapshot`. For example, select the latest completed local snapshot:

```powershell
$dwellgroundSnapshot = Get-ChildItem -LiteralPath .local/recovery -Directory |
    Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'snapshot.json') } |
    Sort-Object Name -Descending | Select-Object -First 1
if ($null -eq $dwellgroundSnapshot) { throw 'No completed F11 snapshot found.' }
.\.venv\Scripts\python.exe scripts/recovery_audit.py --verify-snapshot $dwellgroundSnapshot.FullName
```

To restore a snapshot's database as well (for example one decrypted from an off-device copy), use `--restore-snapshot`. It restores into a new `dwellground_recovery_<id>` database and a fresh drill folder, checks counts, history and media references, and prints per-phase timings; add `--keep` to keep the checked database for switch-over. See [the runbooks](docs/RUNBOOKS.md#restore-from-backup).

```powershell
.\.venv\Scripts\python.exe scripts/recovery_audit.py --restore-snapshot .local/recovery/<snapshot-folder>
```

Offline verification checks artifact hashes and rehearses media restoration into another fresh private drill folder; it does not claim a new database restore. The capture command above exercises both database and media restoration. Old F10 snapshots lack the catalog/media artifacts. Local recovery supports up to 10,000 media files and 1 GiB media data, bounded by the existing per-file limits. Drill folders are retained privately for inspection; there is no automatic retention/deletion policy. See [F11 scope and limits](docs/F11_MEDIA_RECOVERY.md).

This verifies only the guarded development cluster, checks durability/schema/lifecycle/file integrity, temporarily uses the amcheck extension for heap/index checks, then removes it if the tool created it. F11 snapshots under ignored `.local/recovery/` contain source/lock files, private configuration, a PostgreSQL dump, original/derivative media bytes and integrity manifests. They must never be committed or shared. A fresh randomly named project recovery database is created solely for restoration and row-fingerprint comparison, then dropped only after checking its identity. No existing database is overwritten. Rows and file references use one exported PostgreSQL snapshot under table write locks. Media is restored only into a fresh ignored `.local/recovery-drills/<uuid>/` folder and checked against the disposable restored database. Retained files and canonical UUID orphans are preserved; no live file or database is overwritten. Successful snapshots have an atomic `snapshot.json` catalog covering all artifacts. Failed/incomplete snapshots have no success catalog. These same-disk copies are private and unencrypted; they do not provide managed/off-device backup or a production recovery guarantee.

The database helper now fsyncs an exclusive temporary `.env` and atomically replaces the destination. Failed writes preserve the prior configuration; a cluster with missing/truncated credentials is never given invented replacement secrets. Network errors around a database commit may be ambiguous: uploads/workers preserve possibly committed files and use retry keys/leases for recovery.

The F10 offline physical checksum exercise passed after a clean project-cluster stop and before restarting it. These checks support current integrity; they cannot prove that no historical compromise occurred or guarantee survival of hardware failure. Keep an approved encrypted off-device backup and production recovery arrangement before collecting real data. Audit evidence and limits are in the progress tracker.

## Operations check

Count waiting, overdue, stuck, blocked and failed background work, check the retention job is keeping up and that the newest sealed snapshot is within the 24-hour recovery point:

```powershell
.\.venv\Scripts\python.exe scripts/ops_check.py --api http://127.0.0.1:8100
```

It prints counts only and changes nothing. Exit codes: 0 all well, 1 attention needed, 2 the check could not run. Add `--json` for machine-readable output or `--no-backups` to skip the snapshot age. See [F30 readiness](docs/F30_PRODUCTION_READINESS.md).

## Release check

Run every release check on the current commit with one command (clean tree required; it takes about 3-4 hours, mostly the backend suite):

```powershell
.\.venv\Scripts\python.exe scripts/release_check.py
```

It runs Ruff, the secret scan, frontend lint/types/build, the backend suite in resumable groups, all browser journeys and the count-only reports, and keeps redacted logs under `.cache/release/<run>/`. After an interruption, `--resume` continues the same commit; any code change starts over. A skipped test or step never counts as passed. Exit codes: 0 all passed, 1 a step failed, 2 the check could not start. Stop the preview first so its ports are free, and restore it afterwards. After a delivery adds a migration, upgrade the development database first, or the count-only reports refuse to run.

## Load test and founder rehearsal

`scripts/load_test.py seed|serve|add-tenants|run` measures laptop figures on made-up records in the guarded auth test database (see [the load test](docs/F31_LOAD_TEST.md)). `scripts/rehearsal.py start` runs the website and API in test mode on that seeded data so the founder can try every role; `stop` ends leftovers and `mail` shows local test messages. Logins go only to the ignored `.local/rehearsal/logins.txt`. Follow [the founder rehearsal](docs/FOUNDER_REHEARSAL.md). Both need the preview stopped, and any test run clears the seeded data.

## Encrypted off-device backups

Encrypt a sealed snapshot for a separate backup provider. Only the public key belongs on the machine that makes backups; the private key and its passphrase stay with the founder, off the server:

```powershell
.\.venv\Scripts\python.exe scripts/offsite_backup.py keygen --private-out <safe place>\backup.key --public-out backup.pub
.\.venv\Scripts\python.exe scripts/offsite_backup.py seal --snapshot .local\recovery\<snapshot> --public-key backup.pub --destination <backup folder>
.\.venv\Scripts\python.exe scripts/offsite_backup.py restore --archive <backup folder>\<snapshot>.dgbk --private-key <safe place>\backup.key
.\.venv\Scripts\python.exe scripts/offsite_backup.py prune --destination <backup folder> --apply
```

A restore refuses any changed, cut-off or renamed copy and any wrong key or passphrase, and keeps nothing from a refused attempt. `prune` keeps 35 days and always the newest copy; without `--apply` it only reports. `ops_check.py --offsite <backup folder>` alerts when the newest copy is missing or older than 24 hours. The tool writes to a folder and uploads nothing. See [F30 readiness](docs/F30_PRODUCTION_READINESS.md).

## Containment tools

```powershell
.\.venv\Scripts\python.exe scripts/end_sessions.py [--scope staff] [--apply]
.\.venv\Scripts\python.exe scripts/rotate_mfa_key.py status|begin|reencrypt|finish
```

`end_sessions.py` signs everyone (or only staff) out at once; without `--apply` it only counts. `rotate_mfa_key.py` changes the staff authenticator key without re-enrolment: `begin`, restart, `reencrypt`, `finish`, restart. Both print counts only and run only on the project development database. See [the runbooks](docs/RUNBOOKS.md).

## Live-test profile

For a later free live test with invited, made-up tester accounts only (decision 165). Nothing here exposes the app; starting a tunnel or server is a founder decision.

Set `DWELLGROUND_ENVIRONMENT=live_test` with the lines shown in `backend/.env.example`. The API then refuses to start, listing every problem, unless it has secure cookies, the public HTTPS address as its only origin and link origin, the separate `dwellground_live_test` database on this machine reached as the application role, both keys, sign-up off and the API reference pages off. Behind a Cloudflare tunnel, `DWELLGROUND_CLIENT_ADDRESS_HEADER=cf-connecting-ip` keeps each tester's sign-in limits separate. Prepare it with:

```powershell
.\.venv\Scripts\python.exe scripts/live_test.py setup
.\.venv\Scripts\python.exe scripts/live_test.py address https://<public address>
.\.venv\Scripts\python.exe scripts/live_test.py check
.\.venv\Scripts\python.exe scripts/live_test.py testers 5
.\.venv\Scripts\python.exe scripts/live_test.py reset tester-01@example.org
.\.venv\Scripts\python.exe scripts/live_test.py staff --email admin@example.org --name "Live Admin" --role privileged_administrator
```

Logins, staff passwords and setup tokens are saved only in ignored files under `.local/live-test/`; nothing secret is printed.

Start, check and stop the live test on this computer (stop the development preview first; ports 3000 and 8100 must be free):

```powershell
.\.venv\Scripts\python.exe scripts/live_test.py start
.\.venv\Scripts\python.exe scripts/live_test.py status
.\.venv\Scripts\python.exe scripts/live_test.py stop
```

It listens only on `http://127.0.0.1:3000`, so nobody else can reach it until a tunnel is started. The servers read only `.local/live-test/runtime.env` (through `DWELLGROUND_SETTINGS_FILE`), never `backend/.env`. Logs are in `.local/live-test/logs/`.

Back up the live-test database, its files and settings (checked by restoring into a fresh recovery database):

```powershell
.\.venv\Scripts\python.exe scripts/live_test.py backup
```

Snapshots go to ignored `.local/live-test/recovery/`; `recovery_audit.py --restore-snapshot` restores either kind. Stop the live test first for a quiet snapshot. `offsite_backup.py seal --snapshot .local\live-test\recovery\<snapshot>` makes an encrypted off-device copy; keep live-test copies in their own destination folder, and `restore` puts a live-test copy back in `.local/live-test/recovery/`.

The founder's step-by-step list for a live test through a free tunnel is [docs/LIVE_TEST_CHECKLIST.md](docs/LIVE_TEST_CHECKLIST.md).

Check the running live test (counts only; exit 0 all well, 1 attention, 2 could not run):

```powershell
.\.venv\Scripts\python.exe scripts/live_test.py health --offsite <live-test backup folder>
```

## Database roles

The service needs no schema-owner rights. Migrations use the owner; the service uses an application role that reads and writes rows but cannot change the schema; reports can use a read-only role.

```powershell
.\.venv\Scripts\python.exe scripts/database_roles.py apply
.\.venv\Scripts\python.exe scripts/database_roles.py sql --database <database>
```

`apply` prepares the auth test database's application role (the browser journeys run the API and worker as it) and stores its URL in ignored `backend/.env`. `sql` prints the grant statements for a production database, without passwords. Set `DWELLGROUND_MIGRATION_DATABASE_URL` to the owner when the service URL uses the application role; it must name the same database. See [F30 readiness](docs/F30_PRODUCTION_READINESS.md).

## Install DWELLGROUND

Visit `http://127.0.0.1:3000/install` on the laptop for Android/iPhone instructions. The manifest/icons and network-only service worker support installation; private account/API/photo data is not cached. A phone needs a reachable trusted HTTPS site for normal use, or the documented Android USB developer bridge. The current laptop-only preview is not remotely reachable, and no physical phone installation or deployment is claimed. See [access/setup limits](docs/PWA_AND_LOCAL_MAIL.md).

## Pilot operating decisions (F19)

An existing sole-role MFA privileged administrator can open **Account security -> Pilot operating decisions** to record versioned coverage and operating-procedure references. Ordinary administrators/owners/verifiers do not receive this permission. An ordinary landlord sees safe coverage readiness in the property's **Review checklist**. Coverage support never completes identity, authority, visit, photo or publication approval.

The normal registry is empty. Dawaki and Gwarinpa are the planning pair; their operational boundaries, supported categories and evidence/privacy procedures are not automatically approved or seeded. Synthetic decisions are exercised only in the guarded test database. No evidence access, actual scanner/provider activation, real delivery, public marketplace or deployment is included. See [F19 behavior and limits](docs/F19_PILOT_DECISIONS.md) and the [progress tracker](docs/progress_tracker.md) for actual verification results.

## Evidence policy controls (first F20 delivery)

An existing sole-role MFA privileged administrator can open **Account security -> Evidence access and retention policy** to record synthetic policy metadata and inspect retained revisions. Keep undecided durations blank. The normal registry is empty; these records do not approve an actual procedure, schedule erasure, grant file access or activate uploads.

An ordinary landlord can open **Private property drafts**, select their own draft, then choose **Evidence status**. This explains that document intake and staff file viewing are unavailable. Do not upload identity or authority documents as property photos or send them by email. Existing private owner photo previews retain their scanner and ownership checks.

F20's second delivery adds owner document metadata/removal and a **guarded synthetic test-only quarantine** for generated images/PDFs. Its intake cannot be enabled in the development preview. That quarantine stage retains unscanned originals; later guarded stages record exact-byte scans and safe derivatives. Originals and submitted PDFs are never served. Removing a selection or closing an account retains the original and minimal withdrawal history; it does not complete erasure. [Document quarantine contract and limits](docs/F20_DOCUMENT_QUARANTINE.md).

F20 local software is now verified through five bounded deliveries, ending with [temporary staff photo/document access](docs/F20_TEMPORARY_STAFF_ACCESS.md). Guarded scanning and private raster preparation remain separate from viewing authority, findings and publication. Normal intake/readers stay disabled, the real scanner remains unconfigured and normal pilot/policy/document/grant registries remain empty. F21 is in progress through the bounded deliveries recorded below; F21-F32 remain twelve unfinished batches and F32 remains the M1 endpoint. Real operating/privacy approvals, collection, scanner/provider activation, publication and deployment remain unavailable.

## Verify the foundation

```powershell
.\.venv\Scripts\python.exe -m ruff check backend scripts
.\.venv\Scripts\python.exe -m ruff format --check backend scripts
$dwellgroundPytestTemp = Join-Path '.cache' ('pytest-' + [guid]::NewGuid().ToString('N'))
if (Test-Path -LiteralPath $dwellgroundPytestTemp) { throw 'Choose a fresh pytest directory.' }
.\.venv\Scripts\python.exe -m pytest backend/tests -q --tb=no --show-capture=no --basetemp $dwellgroundPytestTemp
.\.venv\Scripts\python.exe -m pip check
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run typecheck
.\.venv\Scripts\python.exe scripts/smoke_check.py
.\.venv\Scripts\python.exe scripts/browser_check.py
```

The foundation integration test performs a migration round trip **only** on `dwellground_test`, after verifying the local cluster, known schema, and absence of user data. Authentication tests use **only** `dwellground_auth_test`, verify its cluster directory/name/port before migrations or cleanup, and remove only synthetic test records. Missing test URLs produce explicit skips, not passed database checks. Do not run the auth pytest suite and the browser suite concurrently because they share the isolated auth test database.

Use a fresh workspace-local pytest temporary directory: Windows can deny access to a shared temp folder left by another run, and pytest may clear an existing `--basetemp` directory. Short failure summaries keep connection arguments out of terminal output; retain/redact configured secrets before inspecting detailed driver diagnostics. This does not disable assertions or turn failures/skips into passes.

The browser helper uses installed headless Microsoft Edge by default (a new temporary browser profile, not your personal profile). It starts the built frontend/API plus a guarded test worker, runs thirty browser workflows and stops its processes. A test-only loopback scanner emulator exercises processing/private previews; this is not actual malware scanning. It creates synthetic staff invitations in a temporary ignored mailbox, then clears test records/messages/originals/derivatives. Registration/CSRF quotas are raised for the larger journey suite; default durable quotas are tested separately in the backend. Staff checks use an independent test-only TOTP client. Set `PLAYWRIGHT_CHANNEL=chrome` to use installed Chrome instead. Logs/results are ignored under `.cache/`.

The smoke check requires a built frontend, a started local database, a migrated development database, and free ports 3000/8100. It temporarily starts the API and frontend, verifies real readiness and API forwarding, then stops those two processes. Logs are in ignored `.cache/smoke/`.

After verification or development:

```powershell
.\.venv\Scripts\python.exe scripts/dev_database.py stop
```

Stopping preserves the local database. Do not commit `.env`, `.local`, `.cache`, identity documents, or real property records.

## Batch boundary

F01-F20 local software is complete as bounded and tested in the [progress tracker](docs/progress_tracker.md). F20 includes policy controls, synthetic quarantine/scanning/raster preparation and temporary staff derivative access. Real intake/readers/scanner/providers and actual operating/privacy approvals remain unavailable. F21 (field visits and independent findings) is in progress through separate appointment, preliminary-finding and visit-photo-quarantine deliveries. F21-F32 remain twelve unfinished batches. Stop after the latest verified delivery until another founder instruction; do not start F22. No publication, live delivery or deployment is authorized.

## Temporary staff image review (F20)

The [fifth F20 delivery](docs/F20_TEMPORARY_STAFF_ACCESS.md) adds dedicated photo/document reviewer capabilities and temporary session/context-bound derivative access. The staff viewer is `/account/evidence-review/<property-reference>` from an accepted assignment. **Normal local access remains disabled**; a real Gmail account is not a test fixture. Only the guarded authentication/browser test harness enables `DWELLGROUND_EVIDENCE_SYNTHETIC_ACCESS` together with synthetic intake, current fictional policy, generated scanned/rendered fixtures and current independent MFA staff duties. Do not turn these test switches on for development/real data. Originals and submitted PDFs are never served.

The viewer clears ephemeral images on close, hiding, navigation and expiry. Confirmed and uncertain revocation have different messages; the server always rechecks grants. Received bytes cannot be recalled. Run the existing guarded browser helper and the focused `backend/tests/auth/test_evidence_access*.py` checks serially; both use the isolated auth test database. Follow the tracker for actual final verification and current batch status. No real scanner/provider, collection, access, publication or deployment is activated.

## Local verification-visit appointments

The first F21 delivery adds proposed appointment times and explicit owner consent, decline and cancellation. In an owned property, open **Review checklist → Verification visit appointment**. A sole-role verifier can open the same appointment from an accepted task in **Preliminary verification assignments**. The normal preview explains that scheduling is disabled; no normal visit records or operating approvals are seeded.

Only the guarded synthetic authentication/browser harness enables `DWELLGROUND_FIELD_VISITS_SYNTHETIC`. Do not enable it for development/real residents. It is separate from the evidence-intake/access switches. Appointment agreement grants no entry, address/contact, photograph or file permission and never proves a completed visit or passed check. Independent findings, evidence references, corrections, administrator review and compensation/payment metadata remain unfinished F21 work. See [the contract and remaining requirements](docs/F21_VISIT_CONSENT.md).

### Independent preliminary findings (synthetic-only)

A current accepted sole-role MFA verifier can open **Independent verification findings** from an assignment. The private screen keeps identity, authority-to-let, photo/location consistency and visit observations separate. Source-backed observations require the authorized viewer, a recent read in the same session and an explicit review attestation. A saved/submitted observation remains unreviewed and never passes a check or approves publication. Positive visit findings remain unavailable.

`DWELLGROUND_FIELD_FINDINGS_SYNTHETIC` is default-off and is enabled only by the guarded generated-fixture authentication/browser harness together with the existing test visit/intake/access switches. Keep all these switches off for normal development/real residents. The normal preview has no findings or real operating approvals; it explains the disabled state. See [the delivery contract and remaining F21 requirements](docs/F21_VERIFIER_FINDINGS.md) and [actual check evidence](docs/progress_tracker.md).

### Separate visit-photo permission and quarantine (synthetic-only)

Open **Separate visit-photo permission and records** from the owner/verifier appointment screen. A time agreement is not photography permission. The owner must explicitly permit private photographs for that exact agreed appointment; only the current assigned MFA verifier may submit generated images during its window with explicit attestation. Files remain inaccessible quarantine: no scan job, preview, download or positive visit result is added. Withdrawal/cancellation retains originals and history.

`DWELLGROUND_VISIT_PHOTOS_SYNTHETIC` defaults off and requires the owned/current auth-test database plus synthetic visit/evidence-intake switches. Never enable it for real residents or normal development operation. Existing readers do not gain access to these files. See [the contract](docs/F21_VISIT_PHOTO_QUARANTINE.md) and [actual verification](docs/progress_tracker.md).

### Retained visit-photo scan status (synthetic-only)

The private visit-photo screen now shows durable scan status. Only the guarded generated-fixture harness can run these jobs. A successful exact-byte scan grants no preview, download, completed visit, finding or publication. Uploads remain appointment-window bound; asynchronous processing afterward still requires the exact unwithdrawn source/consent/duty/context and current policy/retention. Withdrawal cancels jobs while retaining receipts and originals. Keep all normal synthetic switches off and the actual scanner unconfigured. See [the bounded contract](docs/F21_VISIT_PHOTO_SCANNING.md) and [actual checks](docs/progress_tracker.md).

## Reviewed area guides

`/areas` is public and read-only. It shows approved written notes only for areas and categories inside the current approved pilot decision, and an honest empty state otherwise. Field reporters use `/account/area-observations`; administrators use `/account/area-reviews`. `DWELLGROUND_AREA_OBSERVATIONS_SYNTHETIC` defaults off and works only on the owned authentication test database, so the normal preview collects nothing. Do not enable it for development or real observations. Numeric fares and journey times stay out until M2. See [the contract](docs/F26_AREA_GUIDES.md) and [actual verification](docs/progress_tracker.md).
