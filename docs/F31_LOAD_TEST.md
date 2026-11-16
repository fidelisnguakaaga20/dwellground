# F31 third delivery: laptop load test and baseline

Status: **tool built; baseline and the after-fix run measured on this laptop** (decisions 176 and 179). After the D10 fix a 15-minute run at 11 requests a second had no errors and search p95 402 ms; this laptop cannot carry the SRS 40 rate of 55 requests a second (defect D11). The baseline found defect D10 in [the M1 acceptance checklist](M1_ACCEPTANCE.md); the fix is designed in [F31_PUBLIC_INDEX.md](F31_PUBLIC_INDEX.md). Every number here is a laptop figure with the server and the load generator on the same machine. It is **not** the SRS 40 measurement, which needs a 2 vCPU / 4 GB server ([LOAD_TEST_PLAN.md](LOAD_TEST_PLAN.md)).

## What it does

`scripts/load_test.py` works only with made-up records in the guarded auth test database. It never touches the development, live-test or any other database.

| Command | What it does |
| --- | --- |
| `seed [--listings 600 --tenants 650 --workers 4]` | Wipes the auth test records and creates made-up published listings by driving the real owner, administrator and verifier steps: property, rent and charges, location, photo processed by the test scanner, details, availability, submission, assignment, the four checks, review and approval. Positive check findings use the backend tests' stand-in (the only shortcut, reported in every report). Also creates made-up tenants with confirmed email and phone. |
| `add-tenants [--count 200]` | Adds more made-up tenants to an existing dataset. |
| `serve [--processes 2]` | Starts the API on 127.0.0.1:8200 with 2 processes by default (SRS 40 assumes 2 vCPUs) with the test profile, normal rate limits and a 3-second database wait. It does not use the preview's ports (3000/8100) or port 8000 (the founder's other project). |
| `run [--minutes 15 --ramp 2 --reads 50 --writes 5]` | Sends traffic on a fixed schedule whether or not earlier requests finished, and counts latency from the scheduled time, so a slow server cannot hide by slowing the load. Reads: search 45%, listing 30%, photo 15%, area guide 10%. Writes, by signed-in tenants: save/unsave 50%, enquiry 30%, viewing request 20%. Each visitor has its own address in the 198.18.0.0/15 benchmark range, so per-visitor limits behave as in real use. Requests still open a minute after the traffic ends count as failed. At most 200 requests are open at once; beyond that a request is recorded as failed ("not sent") with no latency, so an overloaded server shows in the report instead of jamming the generator. A run that has not finished 3 minutes after its end stops and is marked INVALID. |

Reports go to `.cache/load-test-reports/<time>.txt` and `.json` with p50/p95/p99, errors and status counts per request type, the commit, the power state at start and end, and the dataset. The tool asks Windows not to idle into standby while it runs. It marks a report **INVALID** if it notices a pause of more than 15 seconds.

Typical use: stop the preview, `seed`, start `serve` in one window, `run` in another, then stop `serve` and restore the preview.

## Baseline (11 November 2026, commit `9b42218`, 100 published listings, 400 tenants)

| Measurement | Result |
| --- | --- |
| One search, no other load | about 6 seconds (about 60 ms and about 100 database queries per listing scanned; about 0.2 s with 3 listings) |
| One listing page, no other load | about 70-75 ms |
| Staff check-finding actions while seeding | about 0.4-0.5 s each |
| Run `20261111T223502Z`: 1 read/s and 0.5 writes/s, 2 measured minutes, on battery 81-79% | **Failed.** Every search timed out at 30 s; 92% of all requests failed, because each search needs about 6 s of processor time and 0.45 searches a second already exceeds one core |
| Run `20261111T212457Z`: 50 reads/s and 5 writes/s | **Invalid for latency** (laptop in connected standby for about an hour during the run, before the pause check existed). Its statuses still show total overload: 8 of 6,600 requests succeeded; the rest were refused (503), database connection timeouts, or requests that never finished |

The SRS 40 targets (search p95 below 800 ms and mutations p95 below 1 s at 50 reads/s and 5 writes/s over 10,000 listings) are therefore far out of reach with the current search, at any size. No tuning of the per-listing check can fix this, because the cost grows with every listing scanned (defect D10).

## After the D10 fix (12 November 2026, commit `5208c05`, 100 published listings, 1,430 tenants, plugged in)

| Measurement | Result |
| --- | --- |
| One search, no other load | about 0.05 s (was about 6 s) |
| Overnight run at 50 reads/s and 5 writes/s, one API process | **No report.** About 28 reads a second came back; open requests piled up and the generator spent about 4.7 hours at 100% of a core in its connection pool after 02:53 UTC, until stopped. This led to the open-request limit and the deadline above (decision 179) |
| Trial `20261112T101348Z`: 50 reads/s and 5 writes/s for 2 minutes, two API processes | Overloaded: 69% of requests failed, almost all "not sent" because 200 were already open; answered requests had p95 about 17 s. The tool finished and reported as designed |
| Closed-loop check with a simple client (8 at a time) | about 16-18 requests/s with 2 API processes, about 22-28 with 4. The database, the server and the generator share the laptop, so more processes add less and less |
| Run `20261112T102855Z`: 10 reads/s and 1 write/s, 2 min ramp, 15 measured minutes, two API processes | **Valid, 0 errors** in 9,900 requests. p50/p95/p99 ms: search 59/402/1773, listing 47/360/1511, photo 55/606/2174, areas 46/457/1518, save 146/1051/4696, enquiry 159/1240/5519, viewing 153/850/5691 |

So on this laptop, search meets the SRS 40 p95 (below 800 ms) at 11 requests a second, and the writes are close to their 1 s p95 (save 1.05 s, enquiry 1.24 s). The SRS 40 rate (50 reads/s and 5 writes/s) is about three times what this laptop can carry with two processes (defect D11).

Where a request's time goes (profile of one search, 12 database queries): each send to PostgreSQL costs about 1 ms on Windows, and turning the 50 stored listings into summaries costs about 15 ms. Candidate improvements, only if the real-server measurement needs them: store the summary in the index row, read the pilot decision and the area list once per request instead of in several places, and keep a short cache of the pilot decision within the SRS 40 60-second rule.

## Next

1. The real SRS 40 measurement on a 2 vCPU / 4 GB Linux server, with the 10,000-listing dataset, is part of the founder's hosting decision (F32). Seeding takes about 27 s per listing per worker here, so 10,000 listings would take about 19 hours with 4 workers on this laptop; it was not run.
2. If that measurement misses the target, apply the candidate improvements above.

## Page loading speed (16 November 2026, decision 182)

`node frontend/tests/speed/page-speed.mjs [runs]` (with `scripts/rehearsal.py start` running) measures Largest Contentful Paint on the main public pages and writes `.cache/page-speed/<time>.json`. Profile: Lighthouse's mobile Slow 4G with DevTools throttling (562.5 ms request latency, 1474.56 Kbps down, 675 Kbps up), 4x CPU slowdown, 360 x 800 at 2x, cold load each time (new browser context, cache off, no service worker), headless Edge, 10 loads per page, 20 made-up published listings.

| Page | p75 before | p75 after |
| --- | --- | --- |
| Home | 1.99 s (3 loads) | 2.10 s |
| Search (Rent) | 1.92 s (3 loads) | 2.26 s |
| Listing page | 5.30 s (3 loads) | **2.10 s** |
| Areas | 1.86 s (3 loads) | 1.85 s |
| Area guide | 4.77 s (3 loads) | **1.89 s** |

The listing page and area guide used to read their data only after the app code had loaded and started on the phone, so a slow phone waited for four slow round trips. The website server now reads that public data while building the page; the browser reads it itself only if the server read failed. Report `20261116T160936Z` (10 loads per page). Limits: laptop figures with the website, API, database and browser on one machine and simulated throttling, not real phones on a real network.

## Limits of this test

- The server, PostgreSQL and the generator share the laptop's 8 logical CPUs, and Windows on battery can slow the processor.
- 100 listings, not 10,000. Search reads one indexed table, so its cost depends on the page size (50) more than on the number of listings, but this is not measured.
- One photo per listing; real listings will have more.
- Positive check findings use the stand-in, so the four-check history is shorter than real; the real one can only be slower.
