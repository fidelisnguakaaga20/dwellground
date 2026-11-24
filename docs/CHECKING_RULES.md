# DWELLGROUND checking rules (proposal for the founder, 24 November 2026)

**Status: superseded for publication by SRS-A-003 (25 November 2026).** Owners now list their own houses instantly (decision 204). These checks are kept only as the basis for a later, optional "Checked" badge, which needs a new founder decision.

## 1. Where and what

- **Areas:** Dawaki and Gwarinpa in the FCT, including the estates inside them. Nowhere else yet.
- **House types:** self-contained, flats and houses, for long-term rent.
- **Not covered yet:** land, shops and offices, shared rooms, short stays.
- **Who may list:** the owner directly. No agents, caretakers or managers yet, and there is never an agency fee.

## 2. The checks before a house goes public

| Check | What we look at | Good for |
|---|---|---|
| Owner's identity | A clear photo of one government ID (NIN slip, driver's licence, international passport or voter's card). We look at it and record "checked"; we do not store NIN or BVN numbers. | 180 days |
| Right to let this house | One document linking the owner to this house, for example a C of O, allocation letter, deed or purchase receipt, or a recent electricity bill in their name. | 180 days |
| Visit | A DWELLGROUND checker visits on a day the owner agrees to, confirms the house exists and matches the listing, and takes photos. | 90 days |
| Photos and details | The listing's photos and details match what the checker saw. | Until the listing changes |
| Costs | Rent and every required charge are shown in naira; the agency fee is zero. | Until the listing changes |
| Still available | The owner confirms the house is still free. | 7 days, then it is hidden until confirmed again |

A big change to the house or listing means checking again. After every check passes, the **founder (administrator)** gives the final approval. Nobody approves their own house or their own check.

## 3. Who does what

- **Founder:** administrator. Approves these rules and gives the final approval for each house. Uses an authenticator app to sign in.
- **One checker:** a trusted person who reads the documents and does the visits. They must be a separate person from the founder. Pay per visit is the founder's decision.
- **Owner:** uploads documents and photos, agrees the visit day and keeps the availability up to date.

## 4. Privacy

- Only the checker and the founder can open ID and ownership documents, only while checking that house, and every opening is logged.
- Document files are deleted 90 days after the decision; the record "checked on this date" is kept.
- Tenants see only what was checked and when, for example "Owner identity, right to let and a visit checked on 3 December 2026". We never say "guaranteed" or "fraud-free".
- The privacy notice at /privacy will be updated to say that we collect ID and ownership documents for checking.
- A paid legal (NDPA) review is still recommended once there is money. The founder has decided not to pay for one now.

## 5. What still has to be built

The checking steps already exist in the app, but they run only on the test database. Opening them for real houses on the live site means:

1. Entering these rules in the app (the founder does this as administrator once approved).
2. Unlocking document upload, visit booking, the checker's findings and the final approval on the live site, guarded by these rules. This is code work in several deliveries, each checked before release.
3. Updating the privacy notice.
4. The founder inviting the checker as staff.

Real phone checks (a text-message service) are still needed before tenants can contact owners.
