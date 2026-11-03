# F22 first delivery: exact-version approval and read-time eligibility

Status: first delivery (approval and read-time eligibility) locally complete and verified on 3 November 2026 (decision 132); the public page delivery is next.

The founder approved this plan on 3 November 2026. Follows SRS 15 (publication prerequisites; a verifier submits findings and an authorized administrator decides; landlords never approve their own listings), 16 (separate moderation, availability and freshness; exact-version approval; material changes remove the offer from publication; reconfirming availability never overrides suspension or expired checks; owners can mark rented or withdrawn immediately) and 17 (server-side expiry even if jobs fail). The public page is the second F22 delivery. The endpoint stays F32.

## What changes

- **Approval.** The administrator who assigned the verification duty approves the exact submitted version: review version and context, property version, rental offer and version, the four accepted finding versions and the processed photograph set. Approval is refused unless, at that moment:
  - the owner's account is active, with email and phone confirmed;
  - the preliminary request is current and submitted (its own checks include complete costs, details and fresh availability);
  - identity, letting authority, photo/location and property visit each show a passed check (an accepted, current "Supports further review" finding);
  - every selected photograph is processed and the area has approved pilot coverage.
  The approver can never be the owner or the verifier.
- **Suspension.** Any sole-role administrator with MFA can suspend an approved listing with one structured reason: report under review, evidence concern or policy breach. A suspended listing needs a fresh approval.
- **Read-time eligibility.** A listing is publicly eligible only while all of these still hold, computed on every read rather than by a job:
  - the latest decision is an approval;
  - the review request, property, offer and photograph set are unchanged since approval (any edit removes it until re-approved);
  - none of the four approved findings has changed or expired;
  - the owner is active with confirmed contacts;
  - coverage is approved;
  - availability is declared available and fresh.
  Availability can be reconfirmed without re-approval, but reconfirming never overrides suspension, edits or expired checks. Marking a unit rented, pending or withdrawn takes effect immediately through the existing availability declaration.
- Decisions are kept in an append-only, hash-linked history; downgrade refuses to delete it; the recovery audit counts mismatches.
- An administrator page shows the prerequisites, the decision history state and the current eligibility reasons. An owner status endpoint and page show whether the listing is published, and why not, without staff identities.

## What does not change

- No public page or search in this delivery; F23 search follows the second delivery.
- The capability works only with the existing guarded synthetic findings switch in the owned auth test database; normal mode reports it disabled. No real listing, provider or deployment.

## Checks

Permission and role cases; approval refused for each missing prerequisite; exact-version binding; eligibility lost on property, offer or photograph edits, finding expiry or cancellation, owner deactivation, availability expiry or rented/withdrawn declarations, and suspension; availability reconfirmation keeps eligibility; tamper and recovery; concurrent approve/suspend; downgrade refusal; normal mode disabled. Browser journey, migration and drift, code and frontend checks, full backend run, recovery and preview restoration.
