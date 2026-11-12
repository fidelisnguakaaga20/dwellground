# F31 fourth delivery: a checked public listing index for fast search

Status: **locally complete and verified on 12 November 2026** (decision 177): full release check `20261111T233310Z-99905ff9` on commit `99905ff` passed every step (1303 backend cases, 33 browser journeys; reports after the development database was upgraded to 0045). The repeat load test is next. Fixes defect D10 in [the M1 acceptance checklist](M1_ACCEPTANCE.md), found by the laptop load test ([F31_LOAD_TEST.md](F31_LOAD_TEST.md)).

## Problem

Search re-ran the full publication eligibility check for every candidate listing on every request: owner, review, versions, details, photos, the hash-linked history of all four checks, pilot coverage and availability. On this laptop that is about 60 ms and about 100 database queries per listing. With 100 published listings one search took about 6 seconds with no other load. SRS 40 asks for search p95 below 800 ms at 50 public reads per second over 10,000 listings. No tuning of the per-listing check could close a gap of that size, because the cost grows with the number of listings scanned.

## Rules the fix keeps (SRS 40, 17, 37)

- Public visibility changes within 60 seconds (SRS 40 "controlled public-cache updates"). In practice a change hides the listing in the same moment it commits, and a newly approved listing shows on the next read.
- Server-side reads enforce expiry even when background jobs fail; critical publication eligibility never depends on a worker having run (SRS 17, 37).
- Saving a listing, contact disclosure, enquiries and viewing requests keep the full current eligibility check on every request (SRS 40). They are not changed.
- Fail closed: if anything is uncertain, the listing is hidden, never shown.

## How it works

1. **Table `public_listings`** (migration 0045): one row per listing that passed the full check, apart from pilot coverage. A row holds the publication version it was checked against, the selected place (node, kind and parent), type, bedrooms, furnishing, annual-equivalent rent, mandatory move-in total, available-from date, approval time, the public listing exactly as the listing page shows it, `checked_at` and `valid_until`. `valid_until` is the earliest of the availability confirmation's expiry and each accepted check's expiry. Indexes cover the sort orders and the re-check order.
2. **Change marks by database triggers.** Every insert, update or delete on a table that feeds eligibility or the public text adds a row to `public_listing_changes` for the affected listing, in the same transaction. The trigger is placed on:
   - 28 tables with a property column;
   - `properties` itself and 8 tables reached through an offer, photo or access grant;
   - the owner's account fields (status, confirmed email and phone, phone number).
   An in-place edit of the place catalogue or of an evidence policy revision marks every listing. Busy property tables that neither the check nor the text reads (enquiries, contact reveals, saved listings, viewings, reports and rental outcomes) have no trigger. A test fails if a new table is neither given a trigger nor added to the reviewed list of tables that do not feed the check.
3. **Reads show only clean, unexpired, recent rows that the pilot covers now.** Search, the listing page, its photographs and the saved list read rows that have no change mark, whose `valid_until` is in the future and whose `checked_at` is less than 3 hours old. They also apply the current pilot decision on every request, using the same rule as the full check (`pilot.coverage_reason`). So a pilot change needs no re-check, and the end of the pilot needs no job.
4. **Re-checking.** A re-check runs the existing full check for one listing and then writes or removes its row. It holds a per-listing lock for its transaction, and it reads the marks before the data. It removes only the marks it read, so a change made during the check keeps its mark and the listing stays hidden. Re-checks happen in three places:
   - reads first, for a few marked listings: search up to 5, the saved list up to 20, and a listing page or photo just that listing;
   - a background task in each API process every 2 seconds;
   - a background sweep of rows older than 1 hour, so a row is normally re-checked well before the 3-hour limit hides it. This keeps read-time detection of tampered history, with a bounded delay.
   If re-checking stops or fails for one listing, that listing only stays hidden; nothing that failed a check can appear.
5. **One source of truth.** The row holds the same `PublicListing` the listing page used to build, so search, listing page, photos and saved lists cannot disagree.

The migration marks every listing that already had a publication decision, so the first pass of the API checks them.

## Checked so far

- `tests/auth/test_public_index.py`:
  - every table has a trigger or is reviewed as not feeding;
  - a plain-SQL change to each of the 24 tables the fixture fills hides the listing until it is checked again;
  - deadlines and age hide rows with no check running;
  - live pilot coverage agrees with the full check's rule in 7 variants;
  - a change during a check keeps its mark;
  - a running check is not duplicated;
  - a failing check hides only that listing;
  - the background task picks changes up.
- `tests/auth/test_public_listing.py` unchanged apart from the scan-cap test, which now checks paging (the index has no scan cap).
- Restore drills now expect 93 tables.

The full release check passed (see the status line). Still to do: the load test again (100 listings, then a larger set).

## Not included

No change to approval rules, contact or viewing checks, real data, providers, push or deployment.
