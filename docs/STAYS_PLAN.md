# DWELLGROUND Stays: plan for hotel and short-stay booking

Status: **proposal, not approved for building** (16 November 2026). **Stage 0 was approved as SRS-A-001 and built on 16 November 2026** ([STAYS_STAGE_0.md](STAYS_STAGE_0.md), decision 180); Stages A-D are not approved. This is the founder's idea, written up as a staged plan. It is not an SRS amendment (see `SRS_AMENDMENTS.md` rule 4) and authorizes no work. Each stage starts only when the founder says so, and Stage 0 onwards needs a numbered SRS amendment first.

## The idea

A newcomer to Abuja or Lagos (later anywhere) opens DWELLGROUND and is asked what they want to do:

- **Rent a home** (the existing rental marketplace), or
- **Find a place to stay** (hotels, short-lets, serviced apartments) for a few nights or weeks.

Choosing a stay shows the places available for their dates, with honest prices and checks, and lets them book.

## Why it fits, and the rule that keeps it safe

- Same customer: people moving to a city often need a short stay while they look for a home. "Stay here while you find your home" links the two.
- Reuses what exists: accounts, area guides, search, photos, place checks, honest cost display, reports and moderation.
- DWELLGROUND's difference is **trust**. Short-let scams (fake apartments, deposits sent to strangers) are common in Nigeria, so **checked short-lets** are the strongest version of this idea. Plain hotel booking competes with Hotels.ng, Booking.com and Airbnb.
- **Rental pilot first.** Stays never delay or weaken the M1 rental pilot.

## Stages

| Stage | What it adds | Money handled | Rough effort | Start condition |
| --- | --- | --- | --- | --- |
| **0. Measure demand** | One optional question in the existing private feedback: "Did you need somewhere to stay short-term while searching?" plus a count-only report | None | Days | Rental pilot live; founder approves the question wording |
| **A. Partner stays page** | "Need a place to stay while you search?" page per area, linking out to a booking partner. DWELLGROUND stores no booking, guest or payment data; only a count of clicks per area. Clearly labelled "we may earn a commission" | None (the partner pays commission) | 1-2 weeks | Stage 0 shows demand; founder chooses and signs a partner programme |
| **B. Checked short-lets** | Short-let and serviced-apartment listings checked like rentals: nightly price and every mandatory fee (cleaning, caution deposit) shown in NGN kobo, a date-based availability calendar, enquiries and **booking requests** that the host confirms. No payment in the app; the app warns never to pay before a confirmed, seen place | None | 2-3 months | Stage A works; founder approves short-let rules, verification steps and retention periods |
| **C. Real bookings with payment** | Pay in the app through a licensed provider; money held until check-in, then released; cancellation and refund rules; disputes; hotel partner contracts; support at night when a check-in fails | Yes | 3+ months, plus legal work | Stage B proves demand and income; founder chooses the payment provider, fees, refund terms; legal review (CBN rules, NDPA, tax such as hotel consumption tax) |
| **D. Lagos, then global** | More cities and countries, currencies, languages and time zones | Yes | Per market | Each market approved separately |

## Technical design (how it fits the code without breaking it)

- **Its own section of the backend** (`backend/app/services/stays_*.py` and routes under `/api/v1/stays/...`), with its own tables in new numbered migrations. Rental tables and rental rules are not changed.
- **Own fast public list** (`public_stays`, like decision 177's `public_listings`) so rental search speed is unaffected; date-range availability is checked with indexed ranges.
- **Reuse, do not fork:** accounts, MFA staff, verification assignments and visit checks, photo quarantine and scanning, cost rules (integer kobo, missing mandatory fees never become zero), reports and moderation, notices.
- **Roles:** a host is an ordinary landlord-type account; new staff permissions are separate and never weaken existing staff protections.
- **Privacy from day one:** every new item of personal data (guest names, stay dates, booking history, payments) is added to the data download, closure/anonymisation and retention tools (F29) in the same delivery; retention periods need founder approval.
- **Recovery:** backup/restore drills and their table counts updated with each migration.
- **Pages:** a "Stays" entry in the bottom menu and a first-screen choice ("Rent a home" / "Find a place to stay"); every new page joins the 360 px and accessibility journey.
- **Payments (Stage C only):** provider webhooks verified by signature, idempotent, amounts in kobo, no card data ever stored by DWELLGROUND.
- **Load:** rerun the load test with stay traffic added before each release.
- **Global (Stage D):** the rental rule "explicit NGN, integer kobo" stays; stays add a currency field per listing rather than changing rental costs.

## Founder decisions needed (not decided)

1. Approve an SRS amendment adding Stays (and which stage).
2. Stage 0 question wording.
3. Stage A partner programme and the commission disclosure wording.
4. Stage B short-let rules: what is checked, fees shown, cancellation wording, retention periods.
5. Stage C payment provider, DWELLGROUND fee, refund and dispute terms, legal review.
6. Each new city or country.

## How to start

The founder says, for example, "start Stays Stage 0". Then: write the SRS amendment proposal for approval, then a stage contract document (`docs/STAYS_STAGE_<x>.md`), then build on a `wip/` branch with synthetic data only, full release check, and record it in the tracker and `decisions.md` as usual.
