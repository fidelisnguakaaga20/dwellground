# F29 first delivery: data download, closure grace and anonymisation

Status: **first delivery locally complete and verified on 6 November 2026** (decisions 150-151). This is the first bounded part of SRS F29 / section 39 ("Account closure MUST revoke sessions, withdraw active listings, and begin the approved deletion or anonymization process"; retention MUST distinguish data categories). Synthetic data only. Every retention period below is **proposed, not legally approved**: a Nigerian data-protection review (NDPA 2023) must confirm them before real personal data is collected.

## Retention schedule (proposed)

The founder approved these starting periods on 6 November 2026 ("Continue", decision 150). They live in one place in code (`app/services/retention.py`) and are shown on the public `/privacy` page with a "proposed" label.

| Category | Period | What happens at the end |
|---|---|---|
| Unsubmitted drafts | 12 months after last edit | Deleted (second delivery) |
| Rejected applications | 12 months | Deleted, minimal outcome kept (second delivery) |
| Listing history | 2 years after the listing ends | Deleted or anonymised (second delivery) |
| Raw photos and documents | 90 days after the review decision | Files deleted, review outcome kept (second delivery) |
| Reports and complaints | 2 years after resolution | Deleted (second delivery) |
| Service payment records | 6 years | Kept for tax records, then deleted (second delivery) |
| Sign-in and security logs | 12 months | Deleted (**this delivery**) |
| Backups | 35 days, rolling | Operator task once managed backups exist (F30) |
| Closed accounts | 30-day grace, then anonymised | **This delivery** |

## This delivery

1. **Download my data.** A signed-in ordinary account re-enters its password and receives a JSON file of its own data: profile, roles, notification settings, notices, saved listings, its properties (including its own private address), enquiries with their messages, viewings, reports it filed, feedback it wrote, its sign-in history and account events. It never contains other people's contact details, reports made about the account (SRS 21: the reported person never sees reports), staff notes, password data, tokens or authenticator secrets. Rate limited (3 per hour per account); `Cache-Control: no-store`.
2. **30-day closure grace.** Closing an account works as before (sessions revoked, drafts and listings archived). For 30 days the person can reopen it with their email and password at `/reopen`; the answer is the same generic message whether or not an account exists. Archived drafts stay archived. Reopening is recorded as an account event.
3. **Anonymisation after the grace period.** The retention job replaces the name with "Closed account", the email with an unroutable placeholder, removes the verified phone, the password (replaced by a marker that can never match), sessions, challenges, notices and their deliveries, notification settings, saved listings and the private addresses of the person's properties, and replaces the text of the messages and feedback they wrote with a short placeholder. Records other people or reviews depend on (enquiries, viewings, reports, outcomes, review history) stay, linked to the anonymised account. It is recorded as an account event; afterwards the account cannot be reopened.
4. **Sign-in log retention.** The same job deletes sign-in and security log entries older than 12 months.
5. **Retention job.** `scripts/retention_worker.py` runs only against a guarded project-owned database (the same guard as the notification worker), processes at most 100 accounts per run with `SKIP LOCKED`, and is idempotent.

## Not included

Deletion of drafts, rejected applications, listing history, evidence files, reports and payments (second F29 delivery); backup expiry (F30); correction requests beyond the existing profile settings; real data or providers.
