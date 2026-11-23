# DWELLGROUND SRS amendments

`docs/MASTER_SRS.md` (version 4.0) remains the only SRS. This file does not replace it. It is the numbered record of any changes the founder approves to it.

## Rules

1. Any future change to the SRS needs the founder's explicit approval before it takes effect.
2. Each approved change is numbered here in order: SRS-A-001, SRS-A-002 and so on. Numbers are never reused.
3. Nothing else changes the SRS. Plans, batch contracts, `docs/decisions.md`, `docs/progress_tracker.md`, code and AI or developer suggestions do not amend it, and neither does an instruction to continue work.
4. A proposal is not an amendment until the founder approves it. Proposals are not numbered.
5. An approved amendment changes only the SRS sections it names. Everything else in the SRS stays in force.
6. Entries are not edited or deleted after approval. To change one, approve a new amendment that names the earlier number.

## Each entry records

| Field | Content |
|---|---|
| Number | SRS-A-nnn |
| Approved | Date of the founder's approval and the instruction given |
| SRS sections | Exact sections and requirement IDs changed |
| Change | The previous requirement and the new one |
| Reason | Why the change was approved |
| Effect | Effect on releases, batches, tests and open decisions |

## Approved amendments

### SRS-A-001: optional short-stay question (Stays Stage 0)

| Field | Content |
| --- | --- |
| Number | SRS-A-001 |
| Approved | 16 November 2026. The founder said "Start stage 0" of `docs/STAYS_PLAN.md`, then chose "Approve as written" for the amendment and question wording in `docs/STAYS_STAGE_0.md` |
| SRS sections | Section 21 (Reports, outcomes, and feedback), M1: one added optional item. No existing requirement is changed |
| Change | Previously none. Now: signed-in ordinary accounts MAY answer one optional question, "While looking for a home, do you need somewhere to stay for a few nights or weeks?" (Yes, I need one now / Yes, I needed one earlier / No / Prefer not to say). Answers are private; administrators see totals only, never who answered. Answers are included in the person's data download and deleted when the account is anonymised or 12 months after the answer last changed. The answer never affects search, listings, verification or any other feature |
| Reason | Measure demand for the DWELLGROUND Stays plan before building any booking feature |
| Effect | One small M1 delivery (decision 180, migration 0046). No hotel, short-let, partner, booking, payment or provider. Stages A-D of `docs/STAYS_PLAN.md` each need a further founder decision and amendment |

### SRS-A-002: Google sign-in in M1

| Field | Content |
| --- | --- |
| Number | SRS-A-002 |
| Approved | 22 November 2026. The founder asked "Can you add Google login?", was told it is a plan change, that staff are excluded and that Google learns when someone signs in, and replied "approve SRS-A-002" |
| SRS sections | Section 11 (Authentication and account security), the sentence "Google sign-in is deferred to M2 unless separately prioritized" |
| Change | Previously: Google sign-in deferred to M2. Now: Google sign-in is prioritized into M1 for ordinary accounts (tenants and landlords). The rest of that paragraph stays in force: secure OpenID Connect handling, explicit account linking, and matching email addresses alone MUST NOT silently merge accounts. Staff accounts MUST NOT sign in with Google; they keep password plus staff MFA. Email/password registration and sign-in remain available. Google sign-in stays off until the founder supplies a Google client and enables it; the privacy notice must name Google as a sign-in provider before real users use it |
| Reason | Easier sign-up and sign-in for renters and landlords (attracting users) |
| Effect | One M1 delivery (`docs/GOOGLE_SIGN_IN.md`, decision 192) with its own migration and tests. No other SRS section changes |
