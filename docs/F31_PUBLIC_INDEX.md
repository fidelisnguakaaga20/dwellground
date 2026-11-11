# F31 fourth delivery (planned): a checked public listing index for fast search

Status: **design, not built** (decision 177). Fixes defect D10 in [the M1 acceptance checklist](M1_ACCEPTANCE.md), found by the laptop load test ([F31_LOAD_TEST.md](F31_LOAD_TEST.md)).

## Problem

Search re-runs the full publication eligibility check for every candidate listing on every request: owner, review, versions, details, photos, the hash-linked history of all four checks, pilot coverage and availability. On this laptop that is about 60 ms and about 100 database queries per listing. With 100 published listings one search takes about 6 seconds with no other load; at the 500-candidate scan limit it would take about 30 seconds. SRS 40 asks for search p95 below 800 ms at 50 public reads per second over 10,000 listings. No tuning of the per-listing check can close a gap of that size, because the cost grows with the number of listings scanned.

## Rules the fix keeps (SRS 40, 17, 37)

- Public visibility changes within 60 seconds (SRS 40 "controlled public-cache updates").
- Server-side reads enforce expiry even when background jobs fail; critical publication eligibility never depends on a worker having run (SRS 17, 37).
- Contact disclosure, enquiries and viewing requests keep the full current eligibility check on every request (SRS 40). They are not changed.
- Fail closed: if anything is uncertain, the listing is hidden, never shown.

## Design

1. **Table `public_listings`** (one row per listing that passed the full check): the listing id, the approval event it was checked against, its neighbourhood, type, bedrooms, furnishing, annual-equivalent rent, mandatory move-in total, available-from date, approval time, the public summary and detail exactly as served today, `checked_at`, and `valid_until`. `valid_until` is the earliest time-based deadline: the availability confirmation's expiry, each accepted check's expiry and the pilot decision's end. Indexes cover the search filters and sort orders.
2. **Change marks by database triggers.** Every insert, update or delete on a table that feeds eligibility or the public text marks the affected listing in `public_listing_changes` in the same transaction: properties, rental offers and charges, availability, listing details, photos and their processing jobs, reviews, findings and their events, locations, publication decisions and the owner's account. A change to the pilot decision or the place catalog marks every listing. Triggers sit in the database, so no code path can change these tables without leaving a mark.
3. **Reads use only clean, unexpired, recent rows.** Search and the public detail page read `public_listings` rows that have no change mark, whose `valid_until` is in the future and whose `checked_at` is within the allowed age. A changed listing therefore disappears from public reads in the same moment its change commits; expiry needs no job at all.
4. **Re-checking runs inside the API process.** A small task re-runs the existing full eligibility check for marked listings every few seconds, and also re-checks the oldest rows continuously so no row goes unchecked for long (this keeps read-time detection of tampered history, with a bounded delay). It writes or deletes the row and clears only the marks it processed. If the task stops, listings only disappear: nothing ineligible can appear. A listing approved a moment ago shows within seconds.
5. **One source of truth.** The row holds the same `PublicListing` the detail page builds today, so search, detail and saved lists cannot disagree.

## Checks the delivery needs

- Every trigger: changing each feeding table hides the listing until it is re-checked, including a change made by plain SQL.
- Time: an expired availability confirmation, check or pilot decision hides the listing with the re-check task stopped.
- Suspension, owner deactivation, edits, photo removal and pilot changes hide the listing at once.
- The search results and detail match the full check for the same data.
- The load test reaches the SRS 40 search and mutation targets on this laptop (labelled), then the 10,000-listing dataset is rerun.
- Migration, downgrade refusal, recovery table count and the restore drill include the new tables.

## Not included

No change to approval rules, contact or viewing checks, real data, providers, push or deployment.
