# Owners answer street questions, renters confirm them (SRS-A-004)

Status: **approved 9 December 2026 as SRS-A-004** (`docs/SRS_AMENDMENTS.md`), to be built as decision 223.

## In one sentence

While listing, the owner taps answers to a few simple questions about the house and its street. The house page shows them under "The owner says". Renters who went to a viewing can confirm them, and the Areas page adds them up per area.

## Why

- Owners know their street, and answering takes about a minute. No staff need to visit.
- Renters get the answers they ask first: is the road good, how do I get there, where does water come from, does the street flood.
- Renter confirmations make the answers more trustworthy over time, at no cost.

## The questions (all optional, "Not sure" is always allowed)

| Question | Answers |
|---|---|
| Road to the house | Tarred and good / Tarred but bad / Not tarred |
| Can a car reach the gate all year? | Yes / Not in rainy season / No |
| Bus or keke stop | On this street / Short walk / Far |
| Market or shops | Short walk / Far |
| Where the house gets water | Borehole / Well / Public tap / Water vendor / No regular supply |
| Electricity | Mostly on / On and off / Mostly off |
| Prepaid meter | Yes / No |
| Rainy season: does water collect on the street? | Often / Sometimes / I have not seen it |

These are facts about one house and its street, which a renter can check at a viewing. Whole-area judgements are not asked ("Is the area safe?", "Is it flood-free?"), because an owner who wants to rent will always say yes. Minutes, distances and fares are not asked, because they belong to M2 (SRS section 24).

## How it shows

- **House page:** a "The owner says" box with the answered questions, labelled "DWELLGROUND has not checked these." Unanswered questions are left out, and "Not sure" is shown as "Not stated". Under the rainy-season answer it always says "No report of flooding does not mean flood-free" (SRS section 22).
- **Renter confirmation:** after a confirmed viewing day has passed, the renter is asked once: "Was what the owner said right?" For each answer they choose Yes, No or "I did not check".
  - **Yes** answers show publicly: "2 renters who viewed agreed."
  - **No** answers never show publicly, because an unchecked complaint must not become a public accusation (SRS section 21). They go privately to staff as a report, and the owner sees "A renter who viewed disagreed with your road answer. Please check it."
  - Renters' names are never shown to anyone.
- **Areas page:** per area, for example "Road tarred: owners of 3 of 4 houses say yes". These are labelled as owners' answers, not checked notes.
- **Search:** no new filters at first. One can be added later if renters ask.

## Rules that stay the same

- Owners still never write a phone number, email or exact address (the street box already blocks them).
- Checked area notes by DWELLGROUND reviewers stay separate and keep their own labels.
- Unknown stays different from "no" (SRS section 13).
- Changing an answer clears the agreements given for that answer, so old agreements never support a new answer.

## What it changes in the SRS (SRS-A-004 if approved)

| SRS section | Change |
|---|---|
| 13 Properties and rental listings | Listings MAY include optional owner-answered street facts from a fixed list of questions |
| 22 Focused Location Insights | Owner-answered facts MAY show on the house page and in area totals, labelled as the owner's unchecked answers and kept separate from reviewed observations |
| 21 Reports, outcomes and feedback | Renters with a past confirmed viewing MAY confirm or dispute each answer. Agreements show as a count; disagreements are private and go to moderation |

## What it takes to build

- One migration: answers stored with the house, plus renter confirmations. This adds 2 tables, so restore drills expect 100.
- The answers are included in the owner's data download and the confirmations in the renter's. Confirmations are deleted when the account is anonymised.
- The listing form gets a short new part, "Your street" (optional, tap answers).
- The house page, the Areas page totals and the renter's viewing page get the new parts.
- Checks: backend tests, the listing form and house page browser journeys, then deploy.

Estimated size: one delivery, similar to the house page (decision 219).
