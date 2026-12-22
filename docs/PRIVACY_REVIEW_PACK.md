# DWELLGROUND privacy review pack (NDPA 2023)

Prepared 23 November 2026 from the code and design records, for review by a Nigerian data-protection lawyer or licensed Data Protection Compliance Organisation (DPCO). It is a factual description, not legal advice. Items marked **[Founder]** need the founder's answer; items marked **[Reviewer]** are questions for the reviewer.

## 1. The service and the controller

- DWELLGROUND is a web app (installable on phones) for renting homes in Abuja: renters search checked listings and contact owners; owners list homes, which staff check before publication; reviewed notes describe neighbourhoods.
- Today it runs as a **private live test with made-up accounts only**. Sign-up is closed; no real person's data is collected. This pack is the condition for allowing real users.
- Data controller: **NGU Top Products and Services**, registered business name, CAC number 3628239. Privacy contact: ngutopproductsandservices@gmail.com.
- Business address: 13 Isty Albara Street, Harmony Estate, Dawaki, Abuja.
- The founder acts as the privacy contact until a data protection officer is named.

## 2. Personal data held

| Who | Data | Why | Where it comes from |
|---|---|---|---|
| Every account | Full name, email, password (stored only as a one-way hash), account status, roles, dates | Run the account and sign-in | The person |
| Every account (optional) | Verified phone number | Contact by owners and renters, only if the person turns on sharing | The person, confirmed by a one-time code |
| Accounts using Google (optional, off today) | Google account ID and the email at the time of linking | Sign in with Google | Google, after the person chooses it |
| Every account | Sign-in sessions, security events (sign-in, password reset, MFA use), with dates; no IP address or browser details are stored with them | Security and fraud prevention | The system |
| Every visitor | IP address used only in hashed form to count attempts for rate limits | Stop password guessing and abuse | The system |
| Owners | Property address (private), description, rooms, amenities, rental prices and charges, availability, photos | Show the listing after checks | The owner |
| Owners | Identity and ownership documents (upload switched off today) | Check the person may rent out the home | The owner |
| Owners | Visit appointments and photos taken by a staff verifier, only with the owner's separate consent for that visit | Check the home exists and matches the listing | Staff verifier |
| Renters and owners | Saved listings, enquiry messages (text blocks phone numbers and emails), viewing requests, viewing feedback, rental outcomes | Arrange and follow up rentals | The people involved |
| Anyone | Reports about another user or listing, with reason and note; staff notes | Safety and moderation | The reporter and staff |
| Anyone (hidden today) | Answer to one short-stay interest question | Measure demand for a later service | The person |
| Staff | Name, email, role, authenticator secret (encrypted), backup codes (hashed), staff actions | Run and audit staff work | The system |

Not collected: date of birth, NIN, BVN, bank or card details, location tracking, contacts, health or religion data. No advertising or tracking scripts run on the pages.

## 3. Who can see it

- **The person themselves:** everything about their own account; a full data download is built in.
- **Other users:** public listings show only checked structured details, never the exact address or phone. The exact address goes only to a renter with a confirmed viewing, by the owner's choice, until a day after the viewing. A phone number is shown only if the owner turns on sharing; every reveal is logged and capped.
- **Staff:** by role only, with password plus authenticator. Documents and visit photos are seen only through short-lived, logged, revocable access tied to one review task. A reported person never sees the report.
- **Nobody else.** No data is sold or shared for marketing.

## 4. Service providers (processors) and where data is stored

| Provider | What it handles | Location | Status |
|---|---|---|---|
| DigitalOcean | The server: database, photos, documents, nightly snapshots | London, United Kingdom | In use |
| Cloudflare | Carries all web traffic (sees IP addresses and requests) | Global network, United States company | In use |
| Google | Sign-in only, if the person chooses it | United States company | In use (since 1 December 2026) |
| Brevo | Sign-in and notice emails (sees email addresses and messages) | France (EU) | Chosen, free plan (decision 196) |
| Termii | Phone verification codes (sees phone numbers and the code text) | Nigeria | In use from 22 December 2026, Termii-managed sender "OE Alert" (decision 230) |
| ClamAV | Checks uploaded photos, on our own server | Our server, no outside company | In use (decision 202) |

- **[Reviewer]** Data is stored outside Nigeria (United Kingdom; Cloudflare and Google are US companies). What does the NDPA (sections 41-43) and the GAID require for this transfer: adequacy, contract terms, or consent?
- **[Reviewer]** Which provider contracts (data processing agreements) must be in place before real data?

## 5. How long data is kept

These periods were approved by the founder and are labelled proposed until this review.

| Data | Kept for | Then |
|---|---|---|
| Unsubmitted listing drafts | 12 months after the last edit | Deleted, or details and files removed |
| Rejected listing applications | 12 months | Details, address and files removed; decision kept |
| Ended listings | 2 years after the listing ends | Details, address, messages and photos removed; outcome kept |
| Identity documents and visit photos | 90 days after the review decision | Files deleted; review outcome kept |
| Reports | 2 years after resolution | Private notes deleted; reason and outcome kept |
| Payment records (none yet) | 6 years | Deleted |
| Sign-in and security logs | 12 months | Deleted |
| Closed accounts | 30 days in case the person changes their mind | Anonymised: name, email, phone and Google link removed; records others depend on are kept without identity |
| Short-stay interest answer | 12 months after last change | Deleted |
| Backups | 35 days, rolling | Overwritten |

The app deletes these on schedule; this is tested.

- **[Reviewer]** Are these periods suitable, including the 6 years for payment records?

## 6. People's rights (NDPA sections 34-38)

| Right | How it works today |
|---|---|
| Be informed | Privacy page in the app. **Needs** the controller's name, contact, lawful bases and the provider list above |
| Access and portability | "Download my data" button: a complete copy in a machine-readable file (reports about the person are excluded to protect reporters) |
| Erasure | "Close my account": sessions end, listings are withdrawn, and the account is anonymised after 30 days |
| Withdraw consent | Phone sharing, address sharing, visit photo consent and Google link can each be turned off |
| Rectification | Listings can be edited. **[Reviewer]** confirm whether name and email changes must be self-service or can be by request |
| Object and restrict | **Not built as buttons**; by request to the privacy contact |
| Automated decisions | None: listings are checked by people |

- **[Reviewer]** Is "download excludes reports about the person" acceptable under the right of access, given the reporter's safety?

## 7. Lawful basis (proposed, for review)

| Processing | Proposed basis (NDPA section 25) |
|---|---|
| Account, listings, enquiries, viewings | Contract with the user |
| Security logs, rate limits, fraud and safety reports | Legitimate interest |
| Identity and ownership documents | Consent, or legitimate interest in preventing rental fraud **[Reviewer]** |
| Visit photos | Consent of the owner for that visit |
| Phone and address sharing, Google sign-in, short-stay question | Consent |
| Payment records for tax | Legal obligation |

## 8. Security in place

Passwords hashed; secure, HttpOnly cookies with CSRF protection; strict page script policy; staff need an authenticator; rate limits; uploads held in quarantine and never served as originals; documents and visit photos only through logged temporary access; encrypted authenticator secrets; the server is reachable only through Cloudflare's tunnel with no open web ports; key-only server login; nightly snapshots with tested restores; written incident runbooks with the 72-hour breach notice to the NDPC (section 40).

Gaps before real data: paid off-server backups (DigitalOcean backups and the encrypted off-device copies), a real virus scanner, and real email and SMS providers. All are founder decisions with costs.

## 9. Risk assessment (short DPIA, section 28)

| Risk | Why it matters | What reduces it | Left over |
|---|---|---|---|
| Identity documents leak | Could enable identity fraud | Upload off until approved; quarantine; temporary logged staff access; 90-day deletion | Needs a real scanner and an approved procedure |
| Home address exposed | Safety of owners and occupants | Never public; released per viewing by owner choice; logged | Low |
| Phone numbers harvested | Spam and scams | Owner opt-in; reveals capped and logged; messages block contact details | Low |
| Staff misuse | Insider access | Role permissions, MFA, temporary task-bound access, audit logs | Needs staff agreements **[Founder]** |
| Data lost | Service and trust | Nightly snapshots and tested restores | Off-server copies not yet paid for |
| Transfer abroad | Legal compliance | Reputable providers | Needs the reviewer's answer in section 4 |

- **[Reviewer]** Does this processing need a full DPIA filed or kept on record?

## 10. Questions for the reviewer, in one list

1. Is DWELLGROUND a data controller of major importance under the GAID 2025 at launch, and if so which level, fee and deadlines (registration, compliance audit returns)?
2. What is required for storing data in the United Kingdom and using US providers?
3. Which processor agreements are needed?
4. Are the retention periods in section 5 suitable?
5. Are the lawful bases in section 7 right, especially for identity documents?
6. Is the report exclusion in the data download acceptable?
7. Is a full DPIA required?
8. What must the privacy notice and terms of use contain? (We will draft them from this pack.)
9. Must a data protection officer be named at this size?

## 11. Steps for the founder (free path, decision 193)

1. The privacy notice (`/privacy`) and terms of use (`/terms`) are written from this pack. A paid DPCO review is deferred until DWELLGROUND earns money; until then the wording has not been checked by a lawyer.
2. Keep a real pilot under about 200 people in six months, so registration with the NDPC is not expected to apply; register if that is passed.
3. Before real users: free encrypted backups copied off the server, and providers for email (free tiers exist) and file scanning.
