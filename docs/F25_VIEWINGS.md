# F25 first delivery: viewing requests and guarded address release

Status: implementation in progress (decision 142; the founder delegated the rules on 5 November 2026: "do what you think is the best option").

Follows SRS 20 (requested, alternative proposed, confirmed, declined, cancelled, completed and no-show states; propose, confirm, reschedule, decline or cancel within permissions; actors and timestamps; notices of material changes; no new requests for ineligible listings; request distinct from confirmed appointment; viewing distinct from reservation; protected address and appointment information; tenant viewings separate from verification visits), SRS 19 (exact addresses stay restricted until viewing-sharing conditions are met), BR-01 (viewing requests are free), BR-15 and the M1 plan row F25. Real notifications, reservations, payments and verification visits are not included.

## Requests and appointments

- A signed-in tenant (tenant role, no staff role) with confirmed email and phone can request a viewing of a currently published listing that is not their own, choosing a start time.
- Start times are on the quarter hour, between 08:00 and 17:00 Lagos time (daylight viewings), at least 24 hours and at most 30 days ahead.
- One active viewing (requested, alternative proposed or confirmed, with a future time) per tenant and listing. At most 3 active viewings per tenant and 5 new requests per 24 hours. Per-account write rate limit `viewing_write_limit` (default 30 per 15 minutes). Every new request carries a request id so a lost response can be retried safely.
- The owner can confirm, decline or propose another time. The tenant can confirm an owner's proposed time or propose a different one. Only the person who did not propose the current time can confirm it.
- Either participant can cancel an active viewing before its start time. Rescheduling a confirmed viewing returns it to "alternative proposed" until the other person confirms again.
- Every change carries the viewing's expected version, so a stale screen cannot overwrite a newer change.
- A request or proposal whose time passes without confirmation shows as "expired" and can no longer be confirmed. Confirming requires the listing to be published at that moment; a listing that stops being published blocks new requests, confirmations and address release, but participants can still cancel.
- After a confirmed start time, either participant can record the outcome once, within 14 days: attended (completed) or not attended (no-show). A viewing never counts as a rental or a reservation.
- Every change is kept as a numbered event with the actor (tenant or owner), the action, the time involved and when it happened.

## Address release

- The exact address is shown only to the tenant of a confirmed viewing, only if the owner chose "share the exact address for viewings" in the listing details, only while the listing is published, from confirmation until one day after the start time.
- The address is fetched with a separate request and every fetch is logged (viewing, tenant, time). The owner sees when the address was viewed.
- If the owner did not opt in, the page says so and suggests agreeing a meeting point in the enquiry thread. The page states that an address already seen cannot be taken back.

## Privacy and notices

- Each side sees only a first name or "Owner", never email, phone or account id through viewings. The owner's private listing label is shown only to the owner.
- Notices are in-app only: the viewings list shows how many viewings need your response. No email or SMS is sent; real delivery needs separate founder approval because it costs money.
- The viewing page reminds people to meet in daylight, bring someone if possible and never pay before seeing the home and the documents.

## Data

Migration 0039 adds `viewings`, `viewing_events` and `viewing_address_reveals`. Downgrade refuses while any rows exist. Closing an account does not yet delete viewing history; privacy fulfilment stays separately scoped.

## Not included

Reservations, deposits or payments, calendar sync, real email/SMS, reports of unsafe viewings (F27 reports), verification visits (F21) or any real user, provider, push or deployment.
