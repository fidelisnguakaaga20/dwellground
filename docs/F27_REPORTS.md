# F27 first delivery - reports, rental outcomes and private feedback

Status: first delivery locally complete and verified on 5 November 2026 (decisions 144 and 145). See the progress tracker for test evidence.

This delivery covers SRS 21 for M1: user reports that create private moderation cases, prompt listing suspension, separately labelled rental outcomes and private viewing feedback. Synthetic data only; no email, SMS or other provider is used.

## Reports

- Any signed-in tenant or landlord account (no staff role) with a confirmed email address may report:
  - a **listing** that is published now, or one they have an enquiry or viewing about (never their own);
  - the **other person** in one of their enquiries or viewings.
- The reported person is worked out from the enquiry or viewing. A user can never name an account directly, so reports cannot be used to discover accounts.
- Reasons are the eight SRS 21 categories: false availability, impersonation, hidden charges, misleading photographs, wrong address, suspicious payment request, abusive conduct, unsafe viewing arrangements.
- An optional private note of up to 1000 characters. Phone numbers, emails, handles and links are refused, as in enquiries.
- Limits:
  - one open report per reporter and subject;
  - 5 new reports per 24 hours per account;
  - `report_write_limit` (default 20 per 15 minutes).
- The reporter sees their own reports with state and outcome, and may withdraw one before it is resolved.
- **The reported person never sees a report or who filed it.** No report becomes public. Only a listing suspension shows publicly, through the existing F22 suspended state, which hides the listing.

## Moderation cases

- Only MFA-authenticated sole-role administrators (`reports:moderate`) see the queue.
- A queue item shows the reason, the note, the subject and first names only. It never shows email addresses, phone numbers or exact addresses. Each item also shows how many other open reports concern the same listing and the same person.
- An administrator takes a case (open becomes reviewing). Only that administrator can then act on it.
- **Suspend the listing at once:** this appends an F22 suspension (`report_under_review` or `policy_breach`) to the published listing. Suspension hides the listing, stops new viewing confirmations and stops phone and address release, because all of these already require a published listing. Reinstatement is a fresh F22 approval.
- **Resolve** with `action_taken`, `no_breach_found` or `not_enough_information`, plus an optional staff-only note of up to 500 characters.
- Every change carries the expected version and is kept as a numbered event.

## Rental outcomes

- Either participant of an enquiry or viewing may say a rental was agreed, or take that back.
- Outcomes are stored once per listing and tenant. Labels:
  - `tenant_reported`
  - `owner_reported`
  - `confirmed_by_both`
  - administratively reviewed as `reviewed_confirmed` or `reviewed_not_confirmed`
- After review the parties can no longer change it. Enquiries, contact reveals and viewings never create an outcome on their own.
- Outcomes are private to the two parties and administrators. They are not shown publicly and do not affect verification or publication.

## Private feedback

- After a viewing recorded as attended or not attended, and within 30 days of its time, each side may leave one 1-5 rating and an optional comment of up to 500 characters (contact details refused).
- Only the author sees their own feedback; administrators see recent feedback. There are no public ratings (SRS 21).

## Data

Migration 0040 adds `user_reports`, `user_report_events`, `rental_outcomes`, `rental_outcome_events` and `viewing_feedback`. Its downgrade refuses while any rows exist.

## Not included

- Appeals, sanctions on accounts, and real notifications.
- Public ratings.
- Deletion on account closure (F29).
- Real staff operations or deployment.
