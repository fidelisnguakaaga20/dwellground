# F22 second delivery: minimal public listing page

Status: locally complete and verified on 4 November 2026 (decisions 133-134).

Follows SRS 15 (public wording identifies completed checks and dates; "verified" never implies legal title or fraud-proof status), 16 (public eligibility only while every prerequisite holds) and BR-05. Search and filters are F23; enquiries are F24.

## What changes

- **Public listing detail.** Anyone can read a listing only while the first delivery's read-time eligibility says it is published. Otherwise the response is the same 404 as for an unknown listing, so suspension, edits or expiry reveal nothing.
- **Only structured, reviewed fields are public:**
  - neighbourhood name (never the locality, exact address, or map position);
  - property type, bedrooms, bathrooms, furnishing and the six amenities (present or absent);
  - rent, rent period, upfront periods, available-from date and the backend cost breakdown, with each charge shown by its fixed category, amount, mandatory/optional, refundability and frequency;
  - the approved, processed photographs;
  - the four completed checks, each with the month and year it was accepted (for example "Property visit: Nov 2026"), and the date availability was last confirmed.
- **Never public:** owner identity, contact values and sharing choices, the owner's free text (listing label, area description, description, charge purposes, conditions and receiving party), staff identities, finding outcomes or notes, evidence, exact dates of checks, and any record of suspension.
- **Public photographs** are served only while the listing is published and only for photographs in the approved set, as digest-checked derivatives with no-store caching.
- **Simple public list** of currently published listings, newest approval first, capped at 50 per page. F23 replaces it with search.
- **Wording:** each page states that checks describe specific reviews on the dates shown and do not guarantee legal title, ownership, safety or freedom from fraud.
- Public reads are rate-limited per address, like area guides.

## What does not change

- No search, enquiry, contact disclosure, reminders, real delivery or deployment.
- Publication still needs the guarded synthetic switch; in normal mode no listing can be approved, so the public list is empty.
- No new tables or migration.

## Checks

Published listing visible with only the allowed fields; unknown, unapproved, suspended, edited, expired-availability and deactivated-owner listings all return 404; photographs outside the approved set or after loss of eligibility return 404; responses contain no free text, address, contact or staff values; rate limit; API inventory. Browser journey, code and frontend checks, full backend run, recovery and preview restoration.
