# DWELLGROUND — UNIFIED MASTER SOFTWARE REQUIREMENTS SPECIFICATION

**Version:** 4.0 — Consolidated and corrected baseline  
**Date:** 25 October 2026  
**Product:** DWELLGROUND  
**Status:** Requirements and architecture specification. Implementation is not yet authorized.  
**Initial market:** Selected neighborhoods within Abuja/FCT, Nigeria  
**Currency:** Nigerian Naira, NGN  
**Display timezone:** Africa/Lagos  
**Legal owner:** To be confirmed  
**Proposed tagline:** Know the area. Rent direct. Buy wisely.

This document consolidates the earlier DWELLGROUND specifications: the original rental-focused SRS, the attached ChatGPT master SRS v2.1, and the attached Claude unified SRS v3.0. It resolves conflicting requirements and establishes one baseline for future planning and implementation.

> This is the saved requirements baseline as supplied in the conversation. Consult `progress_tracker.md` for subsequent implementation authorization and actual implementation status; the historical status above does not override a later explicit founder instruction.

---

## 1. Document interpretation

Requirements use the following terms:

| Term | Meaning |
|---|---|
| MUST | Mandatory within the stated release |
| SHOULD | Recommended; deviations require a recorded reason |
| MAY | Optional |
| Proposed default | A design or operating choice selected for this baseline, subject to recorded revision |
| Business hypothesis | Something requiring customer or operational validation |
| Deferred | Excluded from the current release |
| Authorized implementation | Development explicitly permitted by the founder |

Product rules and engineering targets are requirements, not claims that the business has already achieved them.

Illustrative prices, sample calculations, and pilot targets MUST NOT be presented as verified market facts.

## 2. Instructions to any AI or developer

Read this entire document before implementation.

The current authorization covers requirements drafting only. This document does not authorize file changes, implementation code, infrastructure provisioning, paid-service purchases, or deployment.

Once implementation is authorized:

1. Inspect applicable workspace instructions, existing code, and project documentation.
2. Identify the release and requirement identifiers being implemented.
3. Build only the authorized release scope.
4. Work in batches of one or two closely related capabilities.
5. Include applicable migrations, backend changes, frontend changes, documentation, and meaningful tests.
6. Verify critical permissions and business rules through backend tests.
7. Use synthetic development data.
8. Record material decisions and contradictions.
9. Report completed work, validation results, limitations, and remaining work.
10. Continue within the authorized scope without requesting approval for routine implementation decisions.
11. Obtain authorization before materially expanding product scope, changing established fee or privacy policies, or performing externally consequential actions.
12. Do not claim completion without evidence.

No push, merge, production access, deployment, or destructive database operation is authorized by this SRS alone.

## 3. Product identity and independence

DWELLGROUND is an independent property and location-information application.

It MUST have its own product requirements, data, customer accounts, permissions, billing records, secrets, and operating procedures.

DWELLGROUND MUST NOT depend on PriceYard's application, customer data, infrastructure, or business assumptions.

The legal owner MUST be confirmed specifically for DWELLGROUND. A company name appearing in a reference document MUST NOT automatically be adopted.

## 4. Product description

DWELLGROUND helps people find suitable residential accommodation, understand neighborhood conditions, compare disclosed costs, and communicate directly with legitimate property owners.

The long-term application has three connected capabilities:

- **Rent:** Direct rental discovery, transparent costs, enquiries, and viewing coordination.
- **Location Insights:** Dated, sourced information about access, transport, roads, utilities, amenities, and other relevant local conditions.
- **Land Intelligence:** Later-stage land observations, comparisons, research, and a separately protected founder-private workspace.

These capabilities share approved geographic information. They do not all belong in the first release.

## 5. Confirmed facts and unproven assumptions

| Status | Information |
|---|---|
| Confirmed | The founder has firsthand Abuja knowledge from working as an Uber driver. |
| Confirmed | Tenants and passengers ask the founder accommodation-related questions. |
| Confirmed | The founder has software-development knowledge. |
| Confirmed | The founder wants to explore direct landlord–tenant connections that reduce intermediary costs. |
| Confirmed | Current contacts are mainly tenants and passengers. |
| Unproven | Reliable access to participating landlords. |
| Unproven | Sufficient genuine rental inventory. |
| Unproven | Customers' willingness to pay for defined services. |
| Unproven | Sustainable verification and customer-acquisition costs. |
| Unproven | Any particular neighborhood's current prices, fares, flooding, or utility conditions. |

The founder's observations are valuable starting information. They MUST follow the same recording, review, and publication rules as other observations.

## 6. Problems and initial strategy

DWELLGROUND addresses:

- Difficulty finding genuine, available accommodation.
- Difficulty contacting the owner directly.
- Hidden or poorly explained move-in charges.
- Wasted journeys caused by inaccurate listings.
- Inadequate information about unfamiliar neighborhoods.
- Landlords' difficulty handling enquiries, viewings, and listing updates.
- Later, fragmented land-price information and incomplete research records.

The initial strategy is landlord-first supply development in a small operating area.

Acquisition channels MAY include consent-based introductions from existing tenant contacts, property-owner referrals, estate contacts, and properties displaying “To Let” notices.

A contact person or caretaker MUST NOT be treated as the owner without the appropriate evidence.

## 7. Non-negotiable business rules

| ID | Rule |
|---|---|
| BR-01 | Basic tenant search, enquiries, landlord introductions, and viewing requests are free. |
| BR-02 | M1 publishes owner-direct listings only. |
| BR-03 | All mandatory move-in charges must be disclosed before publication. |
| BR-04 | Mandatory charges cannot remain unknown or “discuss later.” |
| BR-05 | Verification describes specific checks; it does not guarantee title, ownership, safety, or freedom from fraud. |
| BR-06 | Paying for a service cannot purchase approval or bypass checks. |
| BR-07 | No rent, tenant deposit, escrow, or land-purchase fund custody in M1. |
| BR-08 | Public observations require recorded provenance, dates, geographic scope, and review status. |
| BR-09 | Sources' private identities and contact information are not automatically public. |
| BR-10 | Never invent listings, prices, fares, verification results, transactions, or customer metrics. |
| BR-11 | Distinguish asking prices, agreed amounts, estimates, completed transactions, and professional valuations. |
| BR-12 | Exact disclosed listing costs use exact amounts; market estimates may use justified ranges. |
| BR-13 | Founder-private records must not be accessible through ordinary customer or administrative permissions. |
| BR-14 | No unsupported criminal allegations, discriminatory area scores, or guarantees that an area is safe or flood-free. |
| BR-15 | Expired or unavailable listings cannot accept new contact disclosures or viewing requests. |
| BR-16 | Major listing changes require review of the current version. |
| BR-17 | Start with two selected pilot neighborhoods; expand through configuration and verified operations. |
| BR-18 | Paid services require defined scope, accepted terms, and auditable payment handling. |

## 8. Release scope

Features MUST carry a release assignment.

| Release | Purpose | Included |
|---|---|---|
| **M0 — Manual validation** | Test supply, demand, operations, and payment interest | Interviews, consent-based introductions, manually checked listings, viewing coordination, dated area observations, quotations |
| **M1 — Rental and area-guide pilot** | Deliver the first usable application | Accounts, owner onboarding, verification, listings, costs, search, enquiries, viewings, focused area guides, basic field assignments, moderation, reporting |
| **M1 optional commercial experiment** | Test one defined paid service | Assisted-listing quotations, acceptance, delivery, and manual payment reconciliation |
| **M2 — Intelligence and research modules** | Extend proven information services | Richer location comparisons, commute tools, maps where justified, land observations, optional founder-private workspace, commercial research |
| **M3 — Recurring services and expansion** | Develop continuing revenue and broader coverage | Landlord-management subscriptions, investor subscriptions, approved representatives, promotions, other validated services |

M2 modules MAY be authorized separately. The rental pilot MUST NOT wait for all land or transport features.

Deferred features include rent collection, escrow, financing, AI price prediction, guaranteed investment recommendations, native applications, and nationwide launch.

## 9. Manual validation and decision evidence

M0 SHOULD run for approximately three to four weeks in two founder-selected neighborhoods.

Suggested activities:

- Contact 15–20 property owners.
- Obtain approximately 10 owners willing to participate.
- Identify 10–20 genuine rental units.
- Interview approximately 20 prospective tenants.
- Record 30–50 useful, dated area observations.
- Test a clearly defined optional landlord service.
- Record actual fieldwork and support costs.

Suggested evidence before a larger commercial build:

- Approximately five qualified enquiries per week.
- Two or three attended viewing journeys.
- Evidence that suitable listings can remain current.
- Three customers accepting a specified paid offer, preferably with actual reconciled purchases.

These are decision aids, not guaranteed outcomes or absolute restrictions on creating a technical prototype.

A quotation, payment, viewing, introduction, and completed rental MUST be recorded as different events.

Manual tools MUST protect private evidence. Identity documents and exact residential details MUST NOT be placed in public spreadsheets or broadcasts.

## 10. Users and permissions

| Role or capability | Permitted activities |
|---|---|
| Guest | Browse eligible listings and published basic area guides |
| Tenant | Save listings, enquire, request viewings, submit corrections and reports |
| Landlord | Manage own properties, submit evidence, respond to enquiries, confirm availability |
| Field reporter | Submit assigned area observations |
| Property verifier | Perform assigned checks and submit evidence |
| Administrator | Review authorized operational records, moderate content, resolve cases |
| Privileged administrator | Manage staff permissions and critical settings |
| Founder-private capability | Access the later private investment workspace |
| Research analyst — M2 | Prepare authorized commercial research |

One account MAY have multiple capabilities.

Public registration MUST NOT grant privileged roles.

Paid status MUST NOT change staff permissions.

Every private-record operation MUST check the user's relationship to that specific record. Hiding a button is not authorization.

Ordinary administrators MUST NOT inherit founder-private access.

## 11. Authentication and account security — M1

The application MUST support:

- Email/password registration.
- Email verification.
- Login and logout.
- Phone verification before enquiries, contact disclosure, or viewing requests.
- Password recovery.
- Session revocation.
- Logout from all devices.
- Staff MFA.
- Account suspension and closure requests.

Passwords MUST use Argon2id through a maintained library.

Sessions MUST be server-managed, revocable, and transported through secure cookies. Authentication credentials MUST NOT be stored in browser `localStorage` or `sessionStorage`.

Proposed session defaults:

| Session | Absolute lifetime | Idle timeout |
|---|---:|---:|
| Standard customer session | 24 hours | 12 hours |
| Remembered customer session | 30 days | 7 days |
| Privileged staff session | 12 hours | 15 minutes |

“Remember me” MUST be off by default. Server-side expiry remains authoritative.

Password-reset tokens MUST be hashed, single-use, and expire after 15 minutes by default. Reset responses MUST limit account enumeration. Password reset MUST revoke existing sessions.

OTP verification MUST have expiry and attempt limits. Provider failure MUST NOT mark a contact verified.

Google sign-in is deferred to M2 unless separately prioritized. When implemented, it MUST use secure OpenID Connect handling and explicit account linking. Matching email addresses alone MUST NOT silently merge accounts.

## 12. Geography and pilot coverage — M1

The geography model MUST support:

- Country.
- State or FCT.
- Applicable administrative unit.
- Neighborhood.
- Estate or locality where relevant.
- Public area description.
- Restricted exact property address.

Administrative types MUST reflect the location rather than assuming every place uses identical subdivisions.

The pilot covers two selected FCT neighborhoods. Nearby locations outside the FCT require an explicit coverage decision.

Coordinates MAY be stored privately for property checks. Public map pins and precise residential coordinates are not M1 requirements.

The system MUST show which areas and information categories are actually supported.

## 13. Properties and rental listings — M1

A property represents a physical rentable unit. A listing represents its rental offer.

Required information includes:

| Group | Information |
|---|---|
| Identity | Property reference, listing reference, owner |
| Location | Approved area, public description, private address |
| Accommodation | Property type, bedrooms, bathrooms, furnishing, amenities |
| Rental terms | Rent, rental period, required upfront periods, available-from date |
| Charges | Mandatory, optional, refundable, and recurring amounts |
| Media | Actual property photographs |
| Availability | Current state and last confirmation |
| Review | Checks, decisions, dates, and approved version |
| Contact | Approved enquiry and sharing preferences |

Initial supported property types include self-contained units, flats, and residential houses.

A draft MAY contain incomplete information. A published listing MUST satisfy all publication conditions.

Unknown information MUST remain distinguishable from “no,” zero, and not applicable.

## 14. Exact move-in costs — M1

Each listing MUST disclose:

- Required upfront rent.
- Agency charge.
- Caution or security deposit.
- Service charge.
- Agreement or legal-documentation charge.
- Estate charges.
- Required utility deposits.
- Other mandatory amounts, individually named.
- Later recurring obligations.

For M1 owner-direct listings, the agency charge MUST be zero. This is a platform condition, not a statement about all Abuja rental arrangements.

Every charge MUST record:

- Amount and currency.
- Purpose.
- Mandatory or optional status.
- Refundability and conditions.
- Frequency.
- Amount due before move-in.
- Receiving party.

The calculation is:

**Total mandatory move-in cost = required upfront rent + mandatory upfront non-rent charges + required refundable deposits.**

Each amount MUST appear once. Refundable deposits are included in required cash while remaining separately labelled.

Optional services MUST NOT inflate the required total.

Mandatory unknown amounts block publication.

Illustrative calculation:

| Item | Amount |
|---|---:|
| One year's rent upfront | ₦2,000,000 |
| Agency charge | ₦0 |
| Refundable caution deposit | ₦100,000 |
| Service charge due before move-in | ₦200,000 |
| Agreement preparation charge | ₦50,000 |
| **Required move-in total** | **₦2,350,000** |

This is synthetic example data, not a market quotation.

Rent period, annual-equivalent rent, upfront rent, and total move-in cost MUST remain separate concepts.

## 15. Verification and publication prerequisites — M1

Checks MUST be recorded independently.

| Check | Establishes only |
|---|---|
| Phone confirmation | Control of a phone number |
| Identity review | Review of identity evidence under the approved procedure |
| Authority review | Review of evidence connecting the person to letting authority for this property |
| Property visit | Recorded existence and observed characteristics at a particular visit |
| Photo/location check | Consistency of submitted information with reviewed evidence |
| Availability confirmation | The owner's current declaration of availability |

For the initial pilot, publication MUST require:

- Active owner account.
- Verified contact details.
- Passed identity review.
- Passed property-specific authority review.
- Completed property visit.
- Approved photographs and listing details.
- Complete disclosed costs.
- Fresh availability confirmation.
- Administrator approval of the current version.

A field verifier submits findings. An authorized administrator makes the publication decision.

Landlords MUST NOT approve their own listings.

Public wording MUST identify completed checks and dates. “Verified” MUST NOT imply legal title clearance or fraud-proof status.

Raw BVN or NIN collection is not a default requirement. Any future use requires an approved purpose, lawful processing arrangement, and appropriate provider.

## 16. Listing state and version control — M1

Moderation, availability, and freshness MUST be separate.

Moderation states:

- Draft.
- Submitted.
- Changes requested.
- Approved.
- Rejected.
- Suspended.
- Archived.

Availability states:

- Available.
- Pending.
- Rented.
- Withdrawn.
- Unknown.

Freshness is calculated from the relevant timestamps and policy.

A listing is publicly eligible only when all publication prerequisites remain satisfied.

Material changes to rent, charges, address, accommodation details, ownership, or letting authority MUST create a new reviewable version and remove the offer from active publication until approved.

Approval MUST identify the exact version reviewed.

Reconfirming availability MUST NOT override suspension, rejection, expired checks, or unapproved edits.

Owners MUST be able to mark a unit rented or withdrawn immediately.

## 17. Freshness and expiry — M1

This baseline uses one rental-availability deadline rather than conflicting 14-day confirmation and 30-day renewal rules.

| Information | Default |
|---|---|
| Rental availability | Valid for 7 days after confirmation |
| Availability reminder | Approximately 48 hours before expiry |
| Identity and authority review | Up to 180 days, or earlier where required |
| Property-visit review | Up to 90 days |
| Material identity, authority, or location change | Immediate reassessment |
| Basic road observations | Review within 90 days or after material change |
| Utility observations | Review within 60 days |
| Fare observations — M2 | Review within 30 days |
| Transport availability — M2 | Review within 60 days |
| Commute samples — M2 | Review within 30 days |
| Flooding information | Event-based and seasonal review |
| Safety advisories | Explicit event-specific review or expiry |

These are configurable operating defaults, not universal statements about how quickly conditions change.

When rental availability expires:

- Active search MUST exclude the listing.
- New enquiries, contact disclosures, and viewings MUST be blocked.
- The owner MUST be prompted to reconfirm.
- Historical records MUST remain internally available.

Server-side eligibility checks MUST enforce expiry even when background jobs fail.

Old area information MAY remain visible as historical information with an unmistakable date and outdated label. It MUST NOT be presented as current.

## 18. Rental search and saved items — M1

Guests MUST be able to search without registration.

Required filters:

- Area.
- Property type.
- Bedrooms.
- Annual-equivalent rent.
- Mandatory move-in budget.
- Furnishing.
- Available-from date where supplied.

Results MUST display the rent period, move-in total, last availability confirmation, and relevant check summaries.

Only eligible listings appear as available.

Authenticated tenants MUST be able to save and remove listings.

Search MUST handle empty results honestly. It MUST NOT invent inventory or silently substitute unsuitable areas.

Commute filters, advanced condition filters, and map search are M2 features dependent on adequate data.

## 19. Enquiries and private contact — M1

An authenticated, phone-verified tenant MUST be able to submit a free enquiry.

M1 supports a question, a landlord response, timestamps, notifications, and open/closed status. Real-time chat is deferred.

Landlord contact information MUST NOT appear in anonymous search responses.

Direct phone or WhatsApp contact MAY be disclosed only when:

- The owner has opted in.
- The tenant meets account requirements.
- The listing is currently eligible.
- Rate limits permit the action.
- The disclosure is logged.

Public source attribution MUST NOT expose private source contacts.

Exact residential addresses remain restricted until viewing-sharing conditions are met.

The application MUST not imply that previously copied information can be recalled from a recipient.

## 20. Tenant viewing workflow — M1

Supported states are:

- Requested.
- Alternative proposed.
- Confirmed.
- Declined.
- Cancelled.
- Completed.
- No-show.

The owner and tenant MUST be able to propose, confirm, reschedule, decline, or cancel within their permissions.

A confirmed viewing MAY disclose the private address to the named participants with the owner's sharing consent.

The system MUST:

- Record actors and timestamps.
- Notify participants of material appointment changes.
- Prevent new requests for ineligible listings.
- Distinguish a request from a confirmed appointment.
- Distinguish a viewing from a reservation.
- Protect address and appointment information.

Property-verification visits and tenant viewings MUST be separate records.

## 21. Reports, outcomes, and feedback — M1

Users MUST be able to report:

- False availability.
- Impersonation.
- Hidden charges.
- Misleading photographs.
- Wrong addresses.
- Suspicious payment requests.
- Abusive conduct.
- Unsafe viewing arrangements.

Reports create private moderation cases. Administrators MUST be able to suspend a listing promptly when warranted.

An unreviewed allegation MUST NOT become a public accusation.

Rental outcomes MUST distinguish:

- Tenant-reported.
- Owner-reported.
- Confirmed by both parties.
- Administratively reviewed.

A click, enquiry, contact disclosure, or viewing MUST NOT automatically count as a completed rental.

Private feedback MAY use a 1–5 rating and comments. Public landlord ratings are deferred until moderation and appeal procedures exist.

## 22. Focused Location Insights — M1

Area guides MUST be useful without requiring a complete city-wide intelligence system.

M1 supports reviewed observations about:

- Main-road access.
- Known transport options.
- Road surface and access limitations.
- Nearby markets and essential amenities.
- Observed water arrangements.
- Supported electricity observations.
- Documented drainage or waterlogging concerns.
- Practical commuting notes.
- Information coverage and gaps.

Every published observation MUST state applicable source, date, geographic scope, method, and review status.

A brief visit MUST NOT be presented as evidence of all-day electricity or year-round access.

Missing information MUST display “Unavailable,” “Not assessed,” or another accurate label.

No report of flooding does not mean flood-free. No recorded incident does not mean guaranteed safety.

Moderated safety information MUST avoid unsupported accusations and discriminatory scoring.

## 23. Provenance, confidence, corrections, and coverage

The system MUST keep these concepts separate:

| Concept | Example |
|---|---|
| Source | Founder, reporter, landlord, resident, published source |
| Method | Property visit, call, document review, journey observation |
| Review state | Pending, approved, rejected |
| Corroboration | One source, multiple independent sources |
| Freshness | Current, historical, outdated |
| Dispute state | Undisputed, disputed, under review |

“Founder-observed” is a source label, not automatic independent verification.

M1 uses explicit review rules and labels. It does not require a numerical confidence score.

The system MUST preserve observation history and correction trails.

User corrections follow:

**Submission → review → verification where needed → approval or rejection → publication.**

Outliers MUST be flagged for review rather than automatically accepted or discarded.

Public displays SHOULD summarize source type and count. Private source identities remain restricted.

Coverage indicators MUST show which categories are present, absent, or outdated. Completeness MUST NOT be represented as a safety or investment-quality score.

## 24. Routes, transport, fares, and commute information — M2

Later location modules MAY support:

- Estate-to-main-road access.
- Route distance to selected destinations.
- Walking, Okada, Keke, buses, taxis, Uber, and Bolt where applicable.
- First-mile and last-mile journey legs.
- Fare observations.
- Peak and off-peak commute samples.
- Applicable route restrictions.

Each observation MUST identify relevant origin, destination, direction, transport mode, travel period, date, source, and units.

Road-route distance MUST be distinguished from straight-line distance.

Ride-hailing quotations MUST be labelled dated observations unless an authorized live integration exists.

A typical commute range requires at least three qualifying recent journey samples across at least two days. The display MUST identify sample size and contributor count.

A single observed journey MAY be shown as a single observation, not as a typical commute.

Supported destinations SHOULD be configured. The system MUST NOT imply reliable coverage of arbitrary destinations.

## 25. Transport and living-cost calculators — M2

Calculations MUST use explicit assumptions.

**Daily transport estimate = sum of all selected journey-leg costs for that day.**

**Monthly transport estimate = daily estimate × selected travel days.**

The system MUST:

- Handle outbound and return journeys explicitly.
- Avoid double-counting return fares.
- Calculate low/high estimates where supported.
- Show observation dates.
- Validate travel-day inputs.
- State when essential data is missing.

A later living-cost estimate MAY combine:

**Monthly-equivalent rent + estimated monthly transport + selected recurring household or service costs.**

One-time charges and refundable deposits MUST remain separate.

An illustrative agency-fee comparison MAY use editable assumptions. It MUST NOT present a hypothetical agency percentage as a documented universal rate or guaranteed saving.

## 26. Area and market comparisons — M2

Users MAY compare two or three supported areas using equivalent available information.

Comparisons MAY include:

- Rent observations by comparable property type.
- Commute observations.
- Transport costs.
- Roads and access.
- Utilities.
- Amenities.
- Documented drainage concerns.
- Data dates, coverage, and limitations.

The system MUST NOT aggregate unlike units into misleading averages.

Numerical area rent ranges require at least three suitably comparable current observations. Otherwise, show individual observations or insufficient-data messaging.

Asking prices, completed rental amounts, and professional valuations MUST remain separate datasets.

## 27. Land intelligence — M2

Land features are not prerequisites for the rental pilot.

Land observations MAY record:

- Area and geographic scope.
- Plot size and units.
- Asking price.
- Source and observation date.
- Land use.
- Road access.
- Utilities.
- Drainage observations.
- Infrastructure information.
- Documentation claims.
- Comparable observations.

**Price per square metre = recorded asking price ÷ recorded plot area in square metres.**

Plot size MUST be positive. Units MUST be converted explicitly.

A numerical comparable asking-price gap requires at least three suitable observations. Three observations are a minimum, not automatic proof of comparability.

Comparison MUST consider location, size, use, access, documentation characteristics, date, and source quality.

The application MUST NOT label land “undervalued,” “safe to buy,” or guaranteed to appreciate solely from asking-price comparisons.

Official title checks, surveying, legal review, and professional valuation remain separate processes.

## 28. Founder-private land workspace — optional M2 module

The founder MAY maintain private:

- Candidate sites.
- Exact coordinates.
- Source contacts.
- Asking and target prices.
- Notes and restricted documents.
- Watchlists.
- Due-diligence tasks.
- Purchase decisions.
- Financial-interest disclosures.

Candidate states:

- Discovered.
- Researching.
- Due diligence pending.
- On hold.
- Rejected.
- Purchased.
- Archived.

Due-diligence task states:

- Not started.
- Requested.
- Pending.
- Confirmed.
- Issue found.
- Not applicable.

The workspace MUST enforce founder-specific permissions across APIs, searches, exports, storage, logs, and background jobs.

Ordinary administrative permissions MUST NOT grant access or allow self-assignment of founder access.

Sensitive private records SHOULD use a separate database schema or equivalent isolation, restricted database privileges, encryption, and controlled key access.

The security design MUST define infrastructure access and recovery boundaries. Application permissions alone MUST NOT be described as protection against every form of infrastructure compromise.

Private opportunities MUST NOT be automatically published or included in commercial reports.

Any founder financial interest in a commercially recommended property MUST be disclosed appropriately.

## 29. Field operations and founder independence

M1 MUST support basic assignments and submitted findings without requiring a complex workforce platform.

Assignments MUST record:

- Task type.
- Property or area.
- Assigned person.
- Checklist.
- Due date.
- Required evidence.
- Submission state.
- Review result.
- Agreed compensation where applicable.
- Payment status.

Field submissions MUST NOT publish automatically.

GPS and photographs are supporting evidence, not proof of ownership or independent verification.

The operating procedure MUST cover property-owner consent, residential privacy, photograph handling, corrections, reassignment, and quality audits.

Contributor payment MUST be separate from publication approval. Compensation rules MUST discourage duplicate or fabricated submissions.

The business MUST document recruitment, checking, moderation, availability updates, support, and incident handling so another trained person can perform routine work after the founder stops driving.

## 30. Revenue and pricing experiments

| Offer | Release | Customer | Charging approach |
|---|---|---|---|
| Basic rental discovery and enquiries | M1 | Tenant | Free |
| Standard listing and baseline review | M1 | Owner | Free |
| Assisted listing preparation | Optional M1 | Owner | Fixed accepted quotation |
| Custom location or land research | M2 | Research customer | Defined report or project fee |
| Listing promotion | M3 | Owner | Clearly labelled placement |
| Landlord-management tools | M3 | Landlord | Subscription |
| Investor intelligence subscription | M3 | Investor | Only with recurring useful data |
| Landlord success fee | M3, conditional | Landlord | Only after separate validation and terms |
| Commercial data access | Later | Business customer | Separate licensed service |

Earlier draft prices remain hypotheses:

- Assisted listing: approximately ₦10,000.
- Promotion: approximately ₦5,000 per 30 days.
- Basic research: approximately ₦15,000.
- Custom research: approximately ₦50,000 upward.
- Investor subscription: approximately ₦5,000 monthly.
- Landlord tools: approximately ₦5,000–₦10,000 monthly.
- Possible flat success fee: approximately ₦20,000–₦30,000.

These MUST NOT become billing defaults without a pricing decision.

A future landlord-funded verification-work fee MUST be clearly separated from the review decision. Payment cannot guarantee a positive result.

## 31. Orders, payments, and financial boundaries

M1 service orders MUST record scope, quotation, expiry, acceptance, delivery, payment, cancellation, and refund status.

Manual confirmation MUST use actual reconciliation. A screenshot alone is insufficient proof of receipt.

The application MUST distinguish:

- Customer acceptance.
- Work completion.
- Payment receipt.
- Refund.
- Reporter compensation.
- Operating expense.

DWELLGROUND service fees are business revenue. Rent paid directly to an owner is not DWELLGROUND revenue.

M1 MUST NOT hold rent, deposits, or purchase funds.

Later payment integrations require backend verification, signed webhook handling, reconciliation, idempotency, and refund procedures. Card credentials MUST NOT be stored.

Before any success-fee implementation, define the event that earns the fee, payer, written acceptance, outcome evidence, dispute process, and measures against undisclosed transfer to tenants.

## 32. User experience

The application MUST be mobile-first, clear, accessible, and usable on average mobile connections.

M1 navigation SHOULD emphasize:

**Home | Rent | Explore Areas | Saved | Account**

Land and research navigation appears only when those modules are released.

Core journeys:

- **Tenant:** Search → listing → costs → checks → area information → enquiry → viewing.
- **Owner:** Register → evidence → property → listing → review → enquiries → availability updates.
- **Field staff:** Assignment → checklist → evidence → submission → feedback.
- **Administrator:** Queue → evidence → decision → audit record.
- **Research customer, later:** Request → quotation → acceptance → payment → report delivery.

The interface MUST include understandable loading, empty, validation, access-denied, offline, and service-failure states where applicable.

Maps MUST be optional to the core experience. A usable list view MUST remain available if map services fail.

PWA installation and offline public-guide access MAY follow in M2. Private evidence and dashboards MUST NOT be cached for unrestricted offline access.

## 33. Architecture and selected stack

Use a modular monolith with one business backend.

| Component | Baseline choice |
|---|---|
| Frontend | Next.js, React, TypeScript |
| Styling | Tailwind CSS; accessible reusable components |
| Backend | Python FastAPI |
| Validation | Pydantic |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Authentication | Server-managed sessions and Argon2id |
| Media | Managed object storage with private/public separation |
| Background processing | Durable database jobs and a small worker |
| API documentation | OpenAPI |
| Backend testing | Pytest and PostgreSQL integration tests |
| Frontend testing | Component tests and browser journey tests |
| Spatial extension | PostGIS when an authorized feature requires it |
| Mapping, later | Licensed map/routing services selected for the use case |

Next.js is selected for the public-page and authenticated-interface baseline. Do not create a second competing frontend application.

The frontend MUST use the backend for business rules. It MUST NOT implement an independent approval, payment, or permission system.

Initial logical architecture:

**Browser → web frontend → application API → PostgreSQL and object storage**

**Background worker → durable jobs → messaging, reminders, media processing, and housekeeping**

Use supported stable dependencies and lock versions during implementation.

Hosting providers MUST be selected after a budget, operational, privacy, and recovery review. No specific provider is approved by this SRS.

## 34. Database entities

Tables MUST be introduced through migrations as their features are implemented.

| Group | M1 logical entities |
|---|---|
| Accounts | Users, user roles, sessions, authentication challenges |
| Geography | Areas, area observations, observation sources |
| Rentals | Properties, rental listings, listing charges, listing reviews |
| Evidence | Media assets, verification cases, evidence associations |
| Tenant activity | Saved listings, enquiries, contact disclosures, viewing requests |
| Outcomes and support | Rental outcomes, reports, feedback |
| Operations | Field tasks, field submissions, contributor payment records, operating expenses |
| Services | Service orders, service payments |
| Platform | Notifications, jobs, policy acceptances, privacy requests, audit logs |

M2 entities MAY include:

- Authentication identities for external sign-in.
- Route destinations and segments.
- Fare observations.
- Commute samples.
- Specialized location-observation details.
- Location corrections.
- Land observations.
- Land comparables.
- Founder-private candidates and due-diligence tasks.
- Research orders and reports.

M3 entities MAY include:

- Plans and subscriptions.
- Promotions.
- Tenancy records.
- Maintenance requests.
- Approved representative assignments.
- Success-fee records.

Shared observation metadata MUST have one authoritative representation. Specialized observation tables MUST reference it rather than maintaining conflicting review or freshness fields.

## 35. Data integrity rules

The system MUST use:

- Appropriate unique identifiers.
- Foreign keys.
- Valid state constraints.
- Appropriate indexes.
- Transactional publication decisions.
- Version-aware updates.
- UTC timestamps.
- Integer-kobo monetary storage.
- Explicit currency.
- Precise plot-size calculations.
- Sanitized audit history.

Required constraints include:

- Unique normalized email.
- Controlled verified-phone ownership and reassignment.
- Unique role assignments.
- One saved-listing relationship per user and listing.
- One current non-archived rental offer per unit.
- Non-negative charges.
- Positive plot sizes.
- Minimum value not greater than maximum value.
- Consistent units and periods.

Concurrent requests MUST NOT create duplicate payments, duplicate active offers, or approval of an outdated version.

Exact addresses, evidence, source contacts, and founder-private information MUST have explicit access classifications.

## 36. API contracts

Use a versioned prefix such as `/api/v1`.

| Group | Required capabilities |
|---|---|
| Authentication | Registration, login, logout, recovery, verification, sessions, MFA |
| Profiles | Own profile and contact-sharing preferences |
| Areas | Published coverage and approved guides |
| Rentals | Eligible search and public details |
| Landlord | Own properties, listings, submissions, availability |
| Verification | Own progress, assigned checks, findings, review |
| Enquiries | Submit, respond, read own, close |
| Contact | Consent-based disclosure |
| Viewings | Request, propose, confirm, decline, cancel, record attendance |
| Reports | Submit and administer cases |
| Outcomes | Report and confirm rental progress |
| Field | Assignments, evidence, feedback, compensation status |
| Services | Quotes, acceptance, delivery, reconciliation |
| Privacy | Requests and authorized handling |
| Administration | Moderation, users, policies, metrics, audits |
| Location, later | Routes, fares, comparisons, corrections |
| Land, later | Approved observations and restricted founder operations |
| Research, later | Requests, quotations, reports |

Every operation MUST define request fields, response fields, authorization, validation, state changes, errors, audit behaviour, and rate limits where relevant.

Public response schemas MUST explicitly exclude restricted fields.

Collections MUST be paginated, with a default of 20 and maximum of 100 records unless an endpoint documents another justified limit.

## 37. Durable jobs and notifications

Background work MUST support:

- Scheduled execution.
- Bounded retries.
- Backoff.
- Deduplication.
- Worker recovery.
- Visible failure status.
- Safe reprocessing.
- Administrative alerts.

M1 jobs include email delivery, phone verification, expiry reminders, review reminders, media processing, and retention work.

External service failure MUST NOT mark a payment received, a user verified, or a listing approved.

Critical publication eligibility MUST not depend on the worker having run successfully.

Transactional messages and optional marketing MUST have separate purposes and preferences.

## 38. Security and uploads

Mandatory protections include:

- HTTPS.
- Secure, HttpOnly cookies.
- Explicit SameSite settings.
- CSRF protection.
- Input validation.
- Object-level authorization.
- Rate limiting.
- Injection and unsafe-content protection.
- Staff MFA.
- Secret management.
- Restricted evidence access.
- Security logging.
- Dependency maintenance.

Proposed upload limits:

| Asset | Limit |
|---|---|
| Property images | Up to 12 per listing |
| Individual image | 10 MB before processing |
| Verification document | 10 MB |
| Image formats | JPEG, PNG, WebP |
| Evidence formats | Approved images and PDF |
| Video | Deferred |

Uploads MUST be validated by content, quarantined, and scanned before publication or staff access.

Public image derivatives MUST have location metadata removed. Private evidence MUST use short-lived authorized access.

Storage paths MUST NOT contain unnecessary names, phone numbers, or identity numbers.

Public images and private evidence MUST not share permissive access rules.

## 39. Privacy, legal review, and records

Before real personal-data collection, the operator MUST approve:

- Legal entity details.
- Applicable property-service obligations.
- Lawful purposes and processing bases.
- Privacy notice.
- Terms.
- Verification procedure.
- Evidence-retention schedule.
- Staff access rules.
- Incident handling.
- Provider arrangements.
- Account-closure and data-request procedures.

Retention MUST distinguish drafts, rejected applications, listing history, evidence, complaints, service payments, authentication records, and backups.

Raw evidence MAY be deleted while a justified minimal review outcome is retained.

Account closure MUST revoke sessions, withdraw active listings, and begin the approved deletion or anonymization process.

Audit logs MUST not contain passwords, OTPs, raw authentication credentials, identity-document copies, or unnecessary private data.

Tenancy templates and expanded land services require appropriate professional review. They MUST NOT be described as replacing legal or official due diligence.

## 40. Reliability, performance, and accessibility

Proposed M1 targets are:

| Measure | Target |
|---|---|
| Mobile layout | Usable at 360 px width without horizontal page scrolling |
| Main public-page loading | p75 LCP at or below 2.5 seconds on a documented mobile/4G test profile |
| Search API | p95 below 800 ms under agreed pilot load |
| Ordinary mutations | p95 below 1 second, excluding uploads and external-service time |
| Test dataset | 10,000 listings with representative associated records |
| Load test | 50 public reads/second and 5 authenticated writes/second for 15 minutes |
| Controlled public-cache updates | Visibility changes within 60 seconds |
| Contact/viewing actions | Current eligibility checked on every request |
| Availability objective | 99.5% monthly during the supported pilot |
| Recovery point | At most 24 hours under the initial backup arrangement |
| Recovery time | Target restoration within 8 hours |

Targets MUST be measured. They are not claims of achieved performance or customer guarantees.

The system MUST have backups, a recoverable media arrangement, monitoring, failed-job alerts, health checks, and tested restoration.

Accessibility work MUST cover keyboard access, visible focus, labels, contrast, useful errors, and information that does not depend on colour alone.

## 41. Acceptance and testing

| Test | Required outcome |
|---|---|
| Unreviewed listing | Not publicly eligible |
| Missing authority review | Publication blocked |
| Unknown mandatory charge | Publication blocked |
| Illustrative cost calculation | ₦2,350,000 |
| Material approved-listing edit | New review required |
| Expired availability | Search exclusion and blocked new contact/viewing actions |
| Worker failure | Expiry still enforced |
| Suspended owner reconfirmation | Does not restore eligibility |
| Cross-owner request | Unauthorized access denied |
| Guest response | No private contact, address, or evidence |
| Evidence link | Unauthorized access denied |
| Paid service | Cannot change review result |
| Staff self-assignment | Blocked |
| Password reset | Existing sessions revoked |
| Duplicate payment event | No duplicate financial effect |
| Rental outcome | Self-reporting remains labelled |
| Founder-private request | Ordinary admin access denied |
| Missing observation | No fabricated value |
| Unsupported commute estimate | Insufficient-data result |
| Account closure | Sessions revoked and offers withdrawn |
| Backup exercise | Working restoration demonstrated |

Tests MUST cover direct API requests, concurrency, wrong inputs, expired credentials, failed providers, and unauthorized record access.

Critical calculations, publication eligibility, private access, reconciliation, and state transitions require automated tests.

Tests for later modules are required when those modules are implemented.

## 42. Business and operating metrics

| Area | Measures |
|---|---|
| Supply | Owners contacted, onboarding started, reviews completed, approved units |
| Demand | Qualified enquiries, viewing requests, confirmed and attended viewings |
| Freshness | Expired listings, reconfirmation time, outdated observations |
| Trust | Hidden-charge complaints, reports, suspensions, correction turnaround |
| Outcomes | Separately labelled introductions and rental outcomes |
| Revenue | Accepted quotes, reconciled purchases, refunds, recurring revenue when applicable |
| Cost | Fieldwork, contributor compensation, support, acquisition, service delivery |
| Independence | Routine work completed without founder intervention |

A paying customer requires a reconciled purchase. A potential customer or accepted quote is not yet paid revenue.

Cost per approved listing and service-delivery margin MUST be monitored before expanding coverage.

## 43. Repository and development sequence

After authorization, organize the application approximately as follows:

| Path | Responsibility |
|---|---|
| `frontend/` | Web application |
| `frontend/src/app/` | Routes and layouts |
| `frontend/src/features/` | Feature interfaces |
| `frontend/src/components/` | Shared components |
| `frontend/src/lib/` | API access and utilities |
| `backend/app/api/` | Versioned endpoints |
| `backend/app/core/` | Configuration and security foundations |
| `backend/app/models/` | Database models |
| `backend/app/schemas/` | API contracts |
| `backend/app/services/` | Business rules |
| `backend/app/jobs/` | Durable background work |
| `backend/app/integrations/` | Provider adapters |
| `backend/migrations/` | Schema migrations |
| `backend/tests/` | Backend verification |
| `tests/e2e/` | Browser journeys |
| `docs/` | SRS, decisions, contracts, procedures, progress |

Do not create unnecessary empty files or future modules.

Recommended implementation sequence:

1. Resolve launch-critical decisions and review M0 evidence.
2. Establish reproducible development and testing foundations.
3. Implement accounts, permissions, recovery, contact verification, and staff MFA.
4. Implement properties, charges, and media handling.
5. Implement verification, review, publication, and expiry.
6. Implement public search and focused area guides.
7. Implement enquiries, contact disclosure, and viewing requests.
8. Implement reports, outcomes, field assignments, and operational dashboards.
9. Add the optional assisted-listing experiment if authorized.
10. Complete critical tests, privacy preparation, restoration testing, and operating procedures.
11. Run an explicitly authorized controlled pilot.
12. Select later modules using evidence.

Security and testing MUST occur throughout development, not only at the final phase.

## 44. Competitive research and unresolved decisions

Competitive research candidates from the earlier drafts include Crest App, Mushrooms, Nigeria Property Centre, PropertyPro, PrivateProperty, Jiji, RentPro, Simpleroomsng, MyAgent, PropertyMarket.NG, RentSmallSmall, NoAgent.NG, NoBroker Nigeria, NoAgency, and Estate Intel.

This is a research list, not confirmation of current operations, pricing, inventory, or service quality.

Before public comparisons, verify current Abuja coverage, available inventory, freshness, fees, and customer experience.

DWELLGROUND MUST NOT claim to be the first direct-rental platform or claim that no competitor offers location intelligence without adequate evidence.

Open decisions remain:

| Decision | Required before |
|---|---|
| Legal owner and registration details | Contracts, public operation, charging |
| Two pilot neighborhoods | Real inventory collection |
| Verification procedure and responsible reviewers | Real evidence collection |
| Retention schedule and privacy arrangements | Real personal-data collection |
| Service pricing and cancellation terms | Accepting paid orders |
| Hosting and operating budget | Production provisioning |
| Messaging and verification providers | Live verification |
| Staff capacity and support arrangements | Controlled public pilot |
| Founder-private module priority | M2 implementation |
| Representative-listing procedure | Any manager or caretaker listing release |
| Deployment authorization | Production release |

Representative accounts, if later approved, MUST have property-specific owner authorization, clearly disclosed capacity, and defined non-commission conditions. They MUST NOT be disguised as owner accounts.

## 45. Definition of done and current status

A feature is complete only when:

- It satisfies its assigned requirements.
- Applicable migrations work.
- Relevant tests pass.
- Permissions and private-data boundaries are verified.
- Error and failure behaviour is implemented.
- Supported screens remain usable.
- Documentation and progress records are current.
- Material unresolved issues are disclosed.
- Required operating procedures exist.

A successful build or attractive interface alone does not establish readiness.

**Current status:** This is the consolidated DWELLGROUND requirements baseline. It defines a focused rental and neighborhood-guide pilot while preserving later land, transport, research, and subscription capabilities. Business validation, launch-critical decisions, implementation, infrastructure, and deployment remain pending.

**Implementation authorization:** Not granted by this document.

**END OF DWELLGROUND UNIFIED MASTER SRS — VERSION 4.0**
