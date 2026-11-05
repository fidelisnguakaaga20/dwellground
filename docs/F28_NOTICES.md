# F28 first delivery - notices, reminders and delivery visibility

Status: **locally complete and verified on 5 November 2026** (decisions 146-147): all 1153 backend cases in three parts, all 32 browser journeys first time, migration 0041/drift, recovery snapshot `20261105T205627Z-006bdaef` and normal preview passed.

This delivery covers the M1 delivery part of F28: reliable in-app notices plus queued email and SMS deliveries with retries and failure visibility. Email and SMS go only to the existing local test sinks (`.local/mail`, `.local/sms`). No real provider is chosen, configured or paid for.

## What creates a notice

Each event creates one in-app notice inside the same database transaction as the event, so a notice is never lost or sent for something that rolled back. The notices are:

| Kind | Recipient | When |
| --- | --- | --- |
| `enquiry_message` | the other participant | a new enquiry or reply. Repeat messages collapse while an earlier notice for the same enquiry is unread. |
| `viewing_requested` | owner | a tenant requests a viewing |
| `viewing_updated` | the other participant | a new time is proposed, or the viewing is confirmed, declined or cancelled |
| `viewing_reminder` | both participants | once per confirmed time, when it is under 24 hours away (queued by the worker) |
| `report_closed` | reporter | an administrator resolves their report |
| `listing_suspended` | owner | an administrator suspends their listing from a report case. This is a required account notice. |

## Content and privacy

- Notices carry only a fixed sentence per kind and a relative link into the app, such as `/account/viewings/{id}`.
- They never include names, message text, phone numbers, email addresses or property addresses.
- The recipient's email address or phone number is read from the account at send time and never stored in the queue.
- Deliveries are cancelled if, at send time:
  - the account is no longer active;
  - the contact detail is no longer confirmed;
  - the person has switched that channel off. Required notices ignore this setting.

## Settings

- Each account has email notices on by default.
- SMS notices are off by default and can be turned on only with a confirmed phone number.
- In-app notices are always kept.
- Changes carry the expected version.

## Delivery

- Each email or SMS is a separate delivery row: `pending`, `sending`, `sent`, `failed` or `cancelled`.
- A worker claims due rows with `FOR UPDATE SKIP LOCKED` and a two-minute lease. It writes to the sink outside the transaction, then records the result only if its lease token still matches, so a stale worker's result is ignored.
- Up to 5 attempts, with backoff of 1, 5, 15 and 60 minutes. After the last attempt the row is `failed`, with a short error code and no details.
- Delivery is at least once: if the result cannot be recorded, the message may be written again.
- The worker is a guarded script (`scripts/notification_worker.py`), like the media worker.

## Administrators

- Sole-role MFA administrators (`notifications:operate`) see a private list of failed and recent deliveries: kind, channel, state, attempts, error code and times, with the account's first name only.
- They can retry a failed delivery at most 3 times. Each retry is counted and starts a fresh round of attempts.

## Data

Migration 0041 adds `notices`, `notice_deliveries` and `notification_preferences`. Its downgrade refuses while any rows exist.

## Not included

- Real email or SMS providers.
- Push notifications.
- Digest emails.
- Staff account administration and recovery changes (later F28 work).
- Deletion on account closure (F29).
