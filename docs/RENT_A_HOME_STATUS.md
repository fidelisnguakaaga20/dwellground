# Rent a home: where it stands (22 November 2026)

Plain status of the one service being finished first (decision 190). Short stays and buying are hidden until renting is done. Detailed evidence is in `M1_ACCEPTANCE.md`.

Key: ✅ built and working · ⚠️ built, not working on the live site yet · ❌ not built · 🔧 needs improving

## Renter

- ✅ Browse rentals with filters: area, property type, bedrooms, furnishing, yearly rent, total move-in budget, available date, sort.
- ✅ Listing page with the exact move-in total in naira (every required charge, deposit once, agency charge zero).
- ✅ Save rentals.
- ✅ Message the owner. Phone numbers and emails typed into messages are blocked; the owner's phone shows only if the owner allows it.
- ✅ Ask for a viewing. The exact address goes only to the confirmed renter, around the viewing date.
- ✅ Report a problem, record whether you rented, give private feedback.
- ✅ Area insights: reviewed written notes per neighborhood; "Not assessed" when there is no note.
- ✅ Account: sign up, sign in, password reset, email and phone verification, download my data, close and reopen account.
- ⚠️ Live site shows no rentals: none can be published yet (see "Why nothing is published").
- ⚠️ Sign-up is closed on the live site (invited made-up testers only), and no email or SMS is connected, so verification links and phone codes cannot be sent.

## Landlord

- ✅ Turn on listing ("List a house for rent") from the account page.
- ✅ Private property drafts: type, rooms, amenities, area, private exact address, move-in costs, weekly availability, photos, what the renter may see.
- ✅ Submit for checks; fix what staff ask for; withdraw or archive.
- ⚠️ Photo upload is blocked on the live site: no virus scanner is running there.
- ⚠️ Identity and ownership document upload is switched off on the live site until the founder approves the procedures and the privacy (NDPA) review is done.

## Staff (renting cannot work without them)

- ✅ Administrator: first look at submissions, assign a checker, review the checker's findings, approve for publication, suspend, handle reports, manage staff.
- ✅ Checker (verifier): accept a duty, arrange a visit with owner consent, visit photos, record findings.
- ✅ Field reporter: write area notes; corrections and disputes.
- ⚠️ No staff accounts exist on the live site yet; the real checking procedures are not yet approved.

## Platform

- ✅ Always-on private server at https://dwellground.com, security protections, staff two-step sign-in, nightly checked backups on the server, automatic security updates.
- ✅ 1,322 backend tests and 35 browser tests run before every update.
- ⚠️ DigitalOcean paid backups are off; no off-device backup copy yet.

## Why nothing is published on the live site

A rental becomes public only after four checks pass: owner identity, letting authority, photos and location, and a property visit. On the live site three things block that, each a founder decision:

1. A virus scanner for photos (free ClamAV can run on the server, but it needs about 1.5 GB of memory, so the server would likely need the 4 GB size).
2. Approved identity, ownership and visit procedures, after the NDPA privacy review.
3. Staff accounts (an administrator and a checker), even if the founder plays both roles for testing.

Making fake "published" rentals on the live site would mean switching off these checks, which the project rules forbid. The full flow with 20 made-up published rentals runs on the laptop rehearsal (`scripts/rehearsal.py start`, `docs/FOUNDER_REHEARSAL.md`).

## Not built

- ❌ Payments: no money moves in the app (by design for now).
- ❌ Paid assisted-listing service (optional, needs a founder decision).
- ❌ Google sign-in (needs a founder decision and a plan change).
- ❌ Maps, commute times and fares (planned for later; area notes are written only).

## Needs improving

- 🔧 Wording: some screens, especially staff screens, use long technical sentences. A plain-language pass is due.
- 🔧 Speed at full planned load is not yet measured on the server (D11).
- 🔧 Manual keyboard and screen-reader check by a person (D4).
- 🔧 One browser test failed once and passed on rerun (staff publication page slow to show); cause unknown, watch it.
- 🔧 Staff actions take about half a second each; fine now, worth speeding up before many listings.

## To open renting to real people (founder decisions)

1. Photo virus scanner (and likely the 4 GB server size).
2. Email and SMS providers.
3. NDPA privacy review; privacy notice and terms.
4. Paid backups and an off-device backup copy.
5. Approve Dawaki and Gwarinpa boundaries and the checking procedures.
6. At least one checker and the first 10-20 real landlords.
