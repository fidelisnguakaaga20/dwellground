# F24 first delivery: enquiries and controlled phone contact

Status: first delivery locally complete and verified on 5 November 2026 (decisions 139 and 141). See the progress tracker for test evidence.

Follows SRS 19 (free enquiries by phone-verified tenants; question, response, timestamps, notifications, open/closed status; contact disclosure only with owner opt-in, eligible tenant, eligible listing, rate limits and logging; no implication that copied details can be recalled) and the M1 plan row F24. Real-time chat, real email/SMS delivery and viewing requests (F25) are not included.

## Enquiries

- A signed-in tenant (tenant role, no staff role) with confirmed email and phone can start an enquiry on a currently published listing that is not their own. One open enquiry per tenant and listing; further questions go in the same thread.
- The tenant and the owner exchange messages of 2 to 1000 characters. Messages are immutable and numbered; each write carries a request id so a lost response can be retried safely, and the expected message count so a stale screen cannot post out of order. At most 50 messages per enquiry.
- Message text may not contain phone numbers, email addresses, handles or links (the same rule as area notes), so nobody can bypass the owner's contact choices.
- Either participant can close an enquiry; closed enquiries are read-only and kept. A tenant can start a new one afterwards.
- The owner sees the tenant's first name only; the tenant sees "Owner". Neither sees the other's email, phone or account id through enquiries.
- Limits: 5 new enquiries per tenant per 24 hours, and a per-account write rate limit (`enquiry_write_limit`, default 30 per 15 minutes).
- Notices are in-app only: unread counts on the account page and enquiry list. No email or SMS is sent; real delivery needs separate founder approval.

## Phone and WhatsApp contact

- The public listing shows `contact_options` (phone and/or WhatsApp) only when the owner chose to share them and has a confirmed phone.
- A tenant who meets the enquiry requirements can reveal the owner's confirmed number for a channel the owner opted into, only while the listing is published. Each reveal is logged (tenant, listing, owner, channel, time). At most 10 different listings per tenant per 24 hours; repeat reveals of the same listing are logged but do not use up the allowance.
- The owner can see who (first name), which channel and when, for their own listings.
- The page states that a number already seen cannot be taken back, and that changing the sharing choice only stops future reveals.

## Data

Migration 0038 adds `listing_enquiries`, `enquiry_messages` and `contact_reveals`. Downgrade refuses while any rows exist. Closing an account does not yet delete enquiry text; privacy fulfilment stays separately scoped.

## Not included

Viewing requests and address release (F25), attachments, editing or deleting messages, moderation queues, reporting abuse, real notifications, pricing or any real user, provider, push or deployment.
