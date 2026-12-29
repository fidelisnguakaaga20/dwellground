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

### SRS-A-003: owners list their own houses (instant listing)

| Field | Content |
| --- | --- |
| Number | SRS-A-003 |
| Approved | 25 November 2026. The founder asked for landlords to list "seamlessly" with only a pop-up warning that fake listings get them removed. I recommended instant listing with light safety: the pop-up, a "Not checked yet" label, a "never pay before you see the house" warning, hiding a listing reported by several people, the private exact address and the phone check. The founder replied "approved" |
| SRS sections | Section 15 (Verification and publication prerequisites) and section 16 (Listing state and version control) |
| Change | Previously: publication needed passed identity, authority, visit and photo/detail checks, administrator approval of the exact version, and material changes needed a new approval. Now: an owner MAY publish their own listing, without documents, a visit or administrator approval, after confirming in a pop-up that the house is theirs or theirs to let and that fake listings are removed and the account banned. It is public only while all of these hold, checked on every read: active owner with confirmed email and phone, house details and private address, an area DWELLGROUND is open in, a supported house type, complete costs, every amenity and sharing choice answered, at least one virus-checked photo, availability confirmed within 7 days, and fewer than three different people with open reports about it. Owner edits take effect directly. Public pages MUST label such listings "Not checked yet" and warn renters never to pay before seeing the house and meeting the owner. Staff MAY remove a listing; a removal while a report is reviewed is undone if the report ends without a breach, any other removal is final. The exact address stays private (F25 rules unchanged). The section 15 checks and administrator approval remain available for a later optional "Checked" badge |
| Reason | Make listing quick and easy so landlords join, while keeping honest labels and fast removal of fake listings |
| Effect | One M1 delivery (decisions 204-205, migration 0048, two new tables; restore drills expect 98 tables). Supersedes the proposal in `docs/CHECKING_RULES.md` for publication; that page now describes only the later optional check. No change to enquiry, viewing, contact or privacy rules |

### SRS-A-004: owners answer street questions, renters confirm them

| Field | Content |
| --- | --- |
| Number | SRS-A-004 |
| Approved | 9 December 2026. The founder said landlords are best placed to give area information ("faster and easier"). I proposed owner street questions with renter confirmation in `docs/OWNER_STREET_FACTS.md`, then explained in plain words that it adds 8 tap questions to listing, shows the answers to renters, and changes the plan, so it needs their yes. The founder replied "Yes, build." |
| SRS sections | Section 13 (Properties and rental listings), section 21 (Reports, outcomes, and feedback) and section 22 (Focused Location Insights). No existing requirement is removed |
| Change | Previously: location information came only from reviewed area observations (sections 22-23), and listings carried only structured house facts and amenities. Now: a listing MAY include optional owner answers to a fixed list of questions about the house and its street: road surface, car access all year, bus or keke stop, market or shops, water source, electricity, prepaid meter, and water collecting on the street in rainy season. "Not sure" stays different from any answer (section 13). The answers MAY show on the public house page and as per-area totals, always labelled as the owner's answers that DWELLGROUND has not checked, kept separate from reviewed observations, with "No report of flooding does not mean flood-free" beside the rainy-season answer. Whole-area judgements (safety, flood-free), minutes, distances and fares MUST NOT be asked (fares and times stay M2, section 24). Renters with a past confirmed viewing of that house MAY say, once per answer, whether it was right. Agreements MAY show as a count; disagreements MUST NOT be public (section 21) and go privately to moderation, and the owner is told which answer was disputed but never by whom. Changing an answer clears the agreements given for it |
| Reason | Owners know their street and can answer in a minute, with no staff visits; renter confirmations make the answers more trustworthy over time at no cost |
| Effect | One M1 delivery (decision 223) with one migration and new tables (restore drills count updated). Answers are in the owner's data download, confirmations in the renter's, and confirmations are deleted at anonymisation. Reviewed area notes (F26) are unchanged |

### SRS-A-005: renters confirm a phone only before an owner's number or a viewing

| Field | Content |
| --- | --- |
| Number | SRS-A-005 |
| Approved | 29 December 2026. The founder asked whether confirmation could be done with Google only, because texts cost money. I explained that Google confirms the email, not the phone, and that the phone check protects renters and owners from fake accounts, and recommended asking renters for a phone only before they see an owner's number or book a viewing, while landlords keep it before listing. The founder replied "Yes, do it" |
| SRS sections | Section 11 (Authentication and account security), the item "Phone verification before enquiries, contact disclosure, or viewing requests", and section 19 (Enquiries and private contact), the sentence "An authenticated, phone-verified tenant MUST be able to submit a free enquiry" |
| Change | Previously: a tenant needed a confirmed phone before sending any enquiry. Now: a signed-in tenant with a confirmed email MAY send enquiries and replies without a confirmed phone. Phone verification is still REQUIRED before contact disclosure (an owner's phone or WhatsApp number) and before requesting or arranging a viewing. Owners still need a confirmed phone before their listing is public (SRS-A-003 unchanged). Message text still blocks contact details, and all enquiry caps and rate limits stay |
| Reason | Most renters only ask questions; letting them do that without a text makes DWELLGROUND easier to use and costs nothing per question, while the phone check stays at the moments a real meeting or a phone number is involved |
| Effect | One small M1 change (decision 238), no migration. Section 19's contact-disclosure conditions are unchanged |

### SRS-A-006: "Remember me" ticked by default

| Field | Content |
| --- | --- |
| Number | SRS-A-006 |
| Approved | 29 December 2026. I suggested keeping people signed in by default because signing in again and again is annoying on a phone. I explained that the SRS requires "Remember me" off by default to protect people on shared phones or cyber-café computers, and recommended ticking it by default with a visible "Untick on a shared phone or computer" hint. The founder replied "Yes, do all the recommendations" |
| SRS sections | Section 11 (Authentication and account security), the sentence "'Remember me' MUST be off by default" |
| Change | Previously: "Remember me" off by default. Now: on the ordinary sign-in page "Remember me" MAY be ticked by default, with a visible hint to untick it on a shared phone or computer. Session lifetimes are unchanged (remembered: 30 days absolute, 7 days idle; standard: 24 hours, 12 hours idle), server-side expiry stays authoritative, "Sign out" and "sign out of all devices" are unchanged, and staff sign-in never offers it |
| Reason | Fewer repeated sign-ins on personal phones (user-friendliness), with the choice still visible for shared devices |
| Effect | One small M1 change (decision 241), no migration and no server change |
