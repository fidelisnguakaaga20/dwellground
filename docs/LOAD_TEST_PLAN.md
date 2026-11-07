# Load-test plan (SRS section 40)

Status: **plan only** (fifth F30 delivery, decision 161). The measurements belong to F31 (M1 acceptance). Nothing here runs against a real server or real data. The SRS says targets "MUST be measured" and are "not claims of achieved performance", so no number below is a result yet.

## Targets

| Measure | Target (SRS section 40) |
|---|---|
| Load | 50 public reads per second and 5 authenticated writes per second, for 15 minutes |
| Search API | p95 below 800 ms under that load |
| Ordinary changes | p95 below 1 second, not counting uploads or outside services |
| Dataset | 10,000 listings with representative related records |
| Main public page | p75 Largest Contentful Paint at or below 2.5 seconds on a documented mobile 4G profile |
| Visibility changes | Within 60 seconds (no public cache exists today, so changes show on the next read) |

Pass also needs **under 1% errors** (excluding refusals the test expects, such as rate limits it deliberately triggers) and no failed integrity checks afterwards.

## Where it runs

- On a **copy of the pilot server's size** (2 vCPU, 4 GB memory), never on the live pilot server or its database. Locally first, on this laptop, to find problems cheaply; the laptop's numbers are labelled as such and do not count as the measurement.
- Against a **separate synthetic database** filled by a generator, with the same migrations as the release. Never with real people's data.
- The load generator runs on a **different machine** from the server, so it does not steal the server's CPU.

## Synthetic dataset

A generator script (written in F31) creates, through the application's own service functions so every rule is applied:

| Records | Count |
|---|---|
| Published listings across both pilot areas' neighbourhoods | 10,000 |
| Owners (ordinary landlord accounts) | 2,500 |
| Tenants with saved listings | 5,000, with 0-20 saves each |
| Processed listing photographs | 5 per listing (small synthetic images) |
| Enquiries and viewing requests | about 20,000 and 5,000 |
| Approved area notes | every category for each neighbourhood |
| Staff accounts | a handful, as in the pilot |

Names, emails and phone numbers use reserved test ranges (`example.com`, fictional numbers). The dataset is deleted after the test and never copied into backups that leave the test machine.

## Traffic mix

**Public reads, 50 per second** (anonymous):

| Share | Request |
|---|---|
| 45% | Search: `GET /api/v1/listings` with area, rent band, rooms and amenity filters, first and later pages |
| 30% | Listing page: `GET /api/v1/listings/{id}` |
| 15% | Listing photo: `GET /api/v1/listings/{id}/photos/{photo}` |
| 10% | Area guides: `GET /api/v1/areas` and `/api/v1/areas/{id}` |

**Authenticated writes, 5 per second** (signed-in synthetic tenants, each with its own session):

| Share | Request |
|---|---|
| 50% | Save or unsave a listing: `PUT` / `DELETE /api/v1/listings/{id}/saved` |
| 30% | Send an enquiry |
| 20% | Request a viewing |

Each simulated person waits between requests, the way people do, and the test ramps up over 2 minutes before the 15 measured minutes.

## Rate limits during the test

The application limits each address (for example 300 public listing reads a minute per address, 120 area reads). Real visitors come from many addresses; a load generator comes from one. In the synthetic test environment only, the per-address limits are raised through their settings (`DWELLGROUND_LISTING_PUBLIC_READ_IP_LIMIT` and similar) so the test measures the application and not the limiter. A separate short run with the normal limits confirms that the limits still refuse excess requests. Production keeps the normal limits.

## Tool

**Locust** (open source, Python, no account or paid service), installed only in the test environment. It reports p50, p95 and p99 per request type and the error rate. k6 is a fine alternative. Either way the choice is free; a hosted load-testing service would cost money and needs the founder's approval.

For the mobile page target, **Lighthouse** in Chrome's mobile emulation with its 4G throttling profile, run 5 times on the home page, search page and a listing page; record the p75 LCP and the profile used.

## What is recorded

- The commit, the server size, the dataset counts and the exact settings changed for the test.
- Per request type: count, p50, p95, p99, errors.
- Server CPU, memory, database connections in use and slowest queries (PostgreSQL's statement statistics, enabled only on the test database).
- Whether anything failed: `ops_check.py` and the recovery audit's integrity checks after the run.
- The restore drill on the same 10,000-listing dataset, timed with `recovery_audit.py --restore-snapshot`, for the 8-hour recovery target in [the runbooks](RUNBOOKS.md#restore-from-backup).

## If a target is missed

Find the slow request in the per-request results and the slow queries, fix the cause (usually an index or a query that loads too much), and run the test again on the new commit. A target is never lowered to make a test pass; changing a target is an SRS change and needs the founder.
