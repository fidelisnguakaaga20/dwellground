# Stays Stage 0: measure short-stay demand

Status: **approved as SRS-A-001, built and verified on 16 November 2026** (decision 180; full release check `20261116T110421Z-e1e243b2` on commit `e1e243b` passed: 1,315 backend cases, 34 browser journeys, retention and operations reports). The founder said "start Stage 0" ([STAYS_PLAN.md](STAYS_PLAN.md)) and approved the amendment and the question wording below as written. Synthetic data only; nothing goes online.

## SRS amendment (approved as SRS-A-001)

| Field | Content |
| --- | --- |
| SRS sections | Adds a subsection to section 21 (Reports, outcomes, and feedback), M1, optional for users |
| Change | None before. New: signed-in users MAY answer one optional question about short-stay need while searching. Answers are private; administrators see counts only, never who answered. Answers are included in the person's data download and deleted when the account is anonymised or after 12 months, whichever comes first. The answer never affects search, listings, verification or any other feature. |
| Reason | Measure demand for the DWELLGROUND Stays plan before building any booking feature |
| Effect | One small M1 delivery; no booking, partner, payment or provider |

## The question (recommended wording)

> **While looking for a home, do you need somewhere to stay for a few nights or weeks?**
>
> - Yes, I need one now
> - Yes, I needed one earlier
> - No
> - Prefer not to say

Optional, one tap, changeable at any time, with a "Why we ask: we may add checked short stays later" line. No free text (so no contact details or personal stories to moderate).

## Where it appears

- On the account page of any signed-in member, as a small card, until answered or dismissed. Dismissing records nothing.
- Never on public pages, never as a pop-up, never blocking an action.

## What is built

- Migration with one table: account, answer, answered time, changed time; one row per account.
- API: read and set your own answer; administrator count-only report (totals per answer, per week, no account ids), and the count added to `retention_worker.py --report` and the operations check.
- Privacy (F29): included in the data download; deleted at anonymisation; retention job deletes answers older than 12 months.
- Recovery: backup/restore drills and table counts updated.
- Pages: the account-page card and the administrator count page join the 360 px and accessibility journey.
- Tests: own-answer only, staff cannot see individual answers, counts are correct, deletion at anonymisation and at 12 months, download includes it; then the full release check.

## As built (decision 180)

- Web addresses: `GET`/`POST /api/v1/auth/stay-demand` (own answer), `POST /api/v1/auth/stay-demand/remove`, and `GET /api/v1/auth/moderation/stay-demand` (totals; sole-role MFA administrators through `reports:moderate`).
- Giving the same answer again changes nothing; "Not now" is kept only in that browser.
- Administrators see it as the "Short-stay question" tab on the Reports and moderation page.
- Checks: 6 backend tests in `tests/auth/test_stay_demand.py` (own answer, staff and totals, download and anonymisation, 12-month deletion, write limit, migration round trip and refusal to drop answers) plus updated retention, privacy, route-list, table-classification and restore tests; a browser journey answers, changes by keyboard and removes at 360 px.
- The every-page accessibility journey checks the account page with the card and, since decision 181, every moderation tab including the totals tab. That check found the weekly table's sideways-scrolling area could not be reached by keyboard; it is now a labelled, focusable region.

## Not built

No hotels, short-lets, partner links, bookings, payments, emails or texts. Stage A needs a separate founder decision after the pilot shows the counts.
