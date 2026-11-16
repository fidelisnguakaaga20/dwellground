# F29 first delivery: data download, closure grace and anonymisation

Status: **first delivery locally complete and verified on 6 November 2026** (decisions 150-151). This is the first bounded part of SRS F29 / section 39 ("Account closure MUST revoke sessions, withdraw active listings, and begin the approved deletion or anonymization process"; retention MUST distinguish data categories). Synthetic data only. Every retention period below is **proposed, not legally approved**: a Nigerian data-protection review (NDPA 2023) must confirm them before real personal data is collected.

## Retention schedule (proposed)

The founder approved these starting periods on 6 November 2026 ("Continue", decision 150). They live in one place in code (`app/services/retention.py`) and are shown on the public `/privacy` page with a "proposed" label.

| Category | Period | What happens at the end |
|---|---|---|
| Unsubmitted drafts | 12 months after last edit | Deleted (step 1); a draft with photos or other links is retired instead (step 2) |
| Rejected applications | 12 months | Retired: details, address and files removed, decision kept (step 2) |
| Listing history | 2 years after the listing ends | Retired: details, address, messages and photos removed, outcome kept (step 2) |
| Identity documents and visit photos | 90 days after the review decision (sooner if the bound evidence policy says so) | Files deleted, review outcome kept (step 2) |
| Reports and complaints | 2 years after resolution | Private notes deleted; reason and outcome kept (second delivery, step 1) |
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

## Second delivery, step 1 (decisions 152-154)

Status: locally complete and verified on 6 November 2026 (see the progress tracker).

1. **Stale bare drafts.** A draft (or archived draft) whose owner has edited nothing for 12 months, counting the draft itself, its rent and charges, availability, details and area, is deleted with those private rows and their histories. A draft linked to anything else (photos, evidence, review, approval, publication, enquiries, viewings, reports, saved listings, outcomes, visits) is **held** and never deleted. The link list is read from the database schema, so a table added later is held automatically; if a link appears between the check and the delete, the database refuses and the draft is kept.
2. **Closed reports.** Two years after a report was resolved or withdrawn, the reporter's note and staff notes are cleared. The reason, state, resolution and event history stay, so moderation patterns and the reporter's own view of the outcome remain.
3. **Due report.** `scripts/retention_worker.py --report` counts what is due in each automated category (including drafts held by links) and changes nothing.
4. Nothing changes the schema; the job keeps batches of 100 with `SKIP LOCKED`.

## Second delivery, step 2 (decisions 155-156)

Status: locally complete and verified on 7 November 2026 (see the progress tracker). The founder approved this step on 6 November 2026 ("approve step2").

1. **Identity documents and visit photos.** The files of an identity or letting-authority document or a visit photograph (the original and every safe page made from it) are deleted 90 days after the review decision, or sooner when the evidence policy the item was collected under sets a shorter raw-file period (a policy can never extend it). The clock starts when the owner removed or withdrew the item, otherwise at the latest decision on the listing made after the upload: approval, suspension, rejection or archive. The rows, digests, scan and review history and the review outcome stay, so a published listing stays published. An item is held while a report about the listing is open, while a newer review is in progress, while a scan or page job is still running, or while a temporary staff viewing grant is live.
2. **Retired listings.** Three rules retire a listing: a draft whose owner has edited nothing for 12 months but which has photos or other links (step 1 deletes only bare drafts); a rejected application never approved, rejected at least 12 months ago and untouched for 12 months; and a listing that was approved once and ended 2 years ago (archived 2 years ago, or its availability lapsed 2 years ago with no edits or new decision since). Retiring archives it through the owner's own archive path if needed (offer, availability, photos, evidence, review and duties close as usual), replaces the title with "Removed under the retention schedule", clears the description, area text and exact address, the charge conditions and receiving party, replaces enquiry message text with "Message removed after the listing ended.", clears viewing feedback text, deletes saved-listing entries and deletes every listing photo, document and visit-photo file. The listing row, review and rejection decision, publication history, outcomes and reports stay as the minimal outcome. Anything under an open report, a running job or a live viewing grant is held.
3. **Deletion records (migration 0044).** `media_erasures` keeps the path, size, digest, category and time of every deleted file; `property_retirements` keeps which rule retired a listing and when. A deletion is recorded and committed before the file is removed, so an interrupted run never leaves an unexplained missing file; the next run removes any file whose deletion already committed. Recovery checks drop recorded deletions from the expected files and refuse a record that does not match its file's size and digest. Downgrading is refused once either table has rows.
4. **Due report.** `retention_worker.py --report` now also counts linked drafts to retire, rejected applications, ended listings, documents and visit photos.

Not in this step: telling the owner by notice when a listing is retired (notices carry fixed sentences; a new kind needs a later change), and listing-photo originals of live listings (they are the owner's own public photos and go when the listing is retired).

## Short-stay question answers (decision 180)

Answers to the optional short-stay question (SRS-A-001) are in the data download as `short_stay_question`, deleted when the account is anonymised, and deleted 12 months after the answer last changed (schedule item `stay_question`).

## Not included

Payment records (none exist yet; no real money moves); backup expiry (F30); correction requests beyond the existing profile settings; real data or providers.
