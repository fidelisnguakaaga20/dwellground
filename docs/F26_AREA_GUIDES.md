# F26 first delivery: reviewed written area guides

The founder approved moving F26 ahead of the remaining F21 and F22 work, with M1 content only (decision 119). This bounded local delivery implements SRS sections 10, 17, 22 and 23. F26 stays in progress until reporter assignments, public corrections and dispute and corroboration labels are added, and F32 stays the endpoint.

## In scope

- Add `area_observations:submit` for sole-role MFA field reporters and `area_observations:review` for sole-role MFA administrators. Nobody reviews their own submission.
- A field reporter submits one written observation for one catalog neighborhood or locality, in one of the seven existing pilot categories, with a source type, method, observation date and geographic scope. Writing stays behind a default-false synthetic switch usable only in the owned authentication test database, so normal mode collects nothing.
- An administrator approves or rejects the exact submitted version; a rejection needs a structured reason. A correction is a new observation that replaces an approved one once approved. A submitter may withdraw an unreviewed observation.
- Public read-only area pages need no account. They show only approved observations for areas and categories inside the current approved F19 pilot decision. With the empty normal registry they show an honest empty state.
- Each public observation shows its category, text, source type, method, scope, observation date and review date. Past its review deadline it stays visible, unmistakably labelled outdated. A supported category with no current observation shows "Not assessed".

## Boundaries

- **No numeric commute times or fares.** Transport and commuting notes are rejected if they contain amounts of money or durations. These remain M2 under SRS sections 24 and 25.
- **No personal data in public text.** Reject email addresses, phone numbers and links. Store source type only, with no source name or contact. Public responses use explicit schemas with no user, submitter or reviewer identifiers.
- **No inventions.** Nothing is seeded, and missing information never becomes a value. There are no scores, averages or safety and flood-free claims.
- Review deadlines are enforced on reads, never by a job. Defaults come from SRS section 17 where it sets one: road access 90 days, water and electricity 60, transport 60, commuting 30. Amenities and drainage use 90 days as a proposed operating default.
- Rows and history are retained. Nothing is deleted. Corrections and rejections keep hash-linked history, covered by restoration checks.
- Public reads are rate limited by client and paginated. Text is rendered as plain text. No private browser storage, and the service worker stays network-only.

## Not in this delivery

Reporter assignments (SRS section 10 says field reporters submit assigned observations, so any reporter may currently submit for any catalog place in synthetic mode only), public or tenant correction requests, dispute and corroboration labels, contributor compensation, photographs, attachments, maps, coordinates, comparisons, real observations, real areas, F21 findings, F22 publication or any provider, deployment or SRS amendment.

## Checks

Run permission, MFA, CSRF, self-review, stale-version, coverage-withdrawal, expiry, text-rule, public-field-leak, concurrency and rate-limit cases; nonempty restoration; a browser journey with synthetic data; the full backend suite and all browser journeys; migration and drift checks; then normal preview with modes off. Record actual results and stop.

Status: this bounded delivery is locally complete and verified on 1 November 2026. F26 stays in progress; see the progress tracker for the results and the remaining work.
