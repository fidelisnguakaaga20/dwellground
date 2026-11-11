# F31 third delivery: laptop load test and baseline

Status: **tool built; baseline measured on this laptop** (decision 176). The baseline found defect D10 in [the M1 acceptance checklist](M1_ACCEPTANCE.md); the fix is designed in [F31_PUBLIC_INDEX.md](F31_PUBLIC_INDEX.md). Every number here is a laptop figure with the server and the load generator on the same machine. It is **not** the SRS 40 measurement, which needs a 2 vCPU / 4 GB server ([LOAD_TEST_PLAN.md](LOAD_TEST_PLAN.md)).

## What it does

`scripts/load_test.py` works only with made-up records in the guarded auth test database. It never touches the development, live-test or any other database.

| Command | What it does |
| --- | --- |
| `seed [--listings 600 --tenants 650 --workers 4]` | Wipes the auth test records and creates made-up published listings by driving the real owner, administrator and verifier steps: property, rent and charges, location, photo processed by the test scanner, details, availability, submission, assignment, the four checks, review and approval. Positive check findings use the backend tests' stand-in (the only shortcut, reported in every report). Also creates made-up tenants with confirmed email and phone. |
| `add-tenants [--count 200]` | Adds more made-up tenants to an existing dataset. |
| `serve` | Starts one API process on 127.0.0.1:8200 with the test profile, normal rate limits and a 3-second database wait. It does not use the preview's ports (3000/8100) or port 8000 (the founder's other project). |
| `run [--minutes 15 --ramp 2 --reads 50 --writes 5]` | Sends traffic on a fixed schedule whether or not earlier requests finished, and counts latency from the scheduled time, so a slow server cannot hide by slowing the load. Reads: search 45%, listing 30%, photo 15%, area guide 10%. Writes, by signed-in tenants: save/unsave 50%, enquiry 30%, viewing request 20%. Each visitor has its own address in the 198.18.0.0/15 benchmark range, so per-visitor limits behave as in real use. Requests still open a minute after the traffic ends count as failed. |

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

## Next

1. Build the checked public listing index ([F31_PUBLIC_INDEX.md](F31_PUBLIC_INDEX.md), decision 177).
2. Rerun this baseline at 100 listings, then seed the full 10,000-listing dataset and run 15 minutes at 50 reads/s and 5 writes/s (laptop figures, labelled).
3. The real SRS 40 measurement happens on a 2 vCPU / 4 GB server, a founder decision.

## Limits of this test

- The server and the generator share the laptop's 8 logical CPUs, and Windows on battery can slow the processor.
- One photo per listing; real listings will have more.
- Positive check findings use the stand-in, so the four-check history is shorter than real; the real one can only be slower.
