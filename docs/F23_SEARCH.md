# F23 first delivery: rental search and saved listings

Status: locally complete and verified on 4 November 2026 (decisions 137-138). See the progress tracker for evidence.

Follows SRS 18 (guest search, required filters, honest empty results, saved items) and the M1 plan row F23. Commute, map and advanced condition filters stay M2.

## Search (anonymous)

- `GET /api/v1/listings` accepts optional filters: `area` (a neighbourhood id from `GET /api/v1/areas`, which lists only the current approved pilot areas), `property_type`, `min_bedrooms`, `furnishing`, `max_annual_rent` and `max_move_in` (whole naira), and `available_by` (a date: units available on or before it; listings without a date are excluded when this filter is used). Sorting is `newest` (default, latest approval first) or `move_in` (lowest mandatory move-in total first).
- Only listings that are published under read-time eligibility appear. Filters run on the same backend cost calculation as the detail page, so the annual-equivalent rent and move-in total match what the tenant sees.
- An area outside the current approved pilot is never substituted: the response returns no items and `area_supported: false`, and the page says the area is not covered yet. An empty supported search says so plainly.
- Each result shows the neighbourhood, type, bedrooms, furnishing, rent and its period, the annual-equivalent rent, the mandatory move-in total, the available-from date, the date availability was last confirmed and the month each of the four checks was accepted.
- Scale: the search scans at most 500 published candidates after database prefiltering on area, type, bedrooms and furnishing. If more exist, the response sets `complete: false` and the page says results may be incomplete. This is enough for the two-area pilot; an indexed search table is a later scalability step.
- Same security as the public page: no-store, cross-site denial and the existing per-address public rate limit. Owner free text, address, contacts and staff details never appear.

## Saved listings (tenants)

- A signed-in account with the tenant role (and no staff role) can save a currently published listing (`PUT /api/v1/listings/{id}/saved`), remove it (`DELETE`, idempotent) and read its list (`GET /api/v1/listings/saved`). Saving needs CSRF and a write rate limit; at most 200 saved listings per account.
- Saving an unpublished or unknown listing returns the same 404 as the public page. The saved list shows full summaries only for listings that are still published; others show only "no longer available" with the date saved, so nothing private is revealed.
- New table `saved_listings` (migration 0037). It holds only the account, the listing and the time. Downgrade refuses while saved rows exist. Account closure does not yet delete saved items; privacy fulfilment stays separately scoped.

## Pages

- `/listings` gains a filter form that works without JavaScript (plain query parameters), area choices from the approved pilot list, honest empty and unsupported-area messages, and the richer result cards.
- Listing detail shows a Save/Remove button for tenants; guests are invited to sign in. New private page `/account/saved-listings`.

## Not included

No enquiries or contact (F24), viewing requests (F25), map, commute or advanced filters, alerts, ranking by verification strength, or any real listing, provider, push or deployment.
