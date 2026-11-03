# F21 ninth delivery: verifier compensation and payment-status metadata

Status: locally complete and verified on 3 November 2026 (decision 130); F21's M1 local software scope is complete.

Continues under the founder's instruction to move to the next best batch after each verified delivery. Follows SRS 29 (assignments record agreed compensation and payment status; contributor payment is separate from publication approval; compensation rules discourage duplicate or fabricated submissions) and SRS 31 (reporter compensation is distinct from other money records). This is the last planned F21 delivery; the endpoint stays F32.

## What changes

- Each accepted verification duty (one property, one accepted assignment version) can carry one compensation record with an append-only, hash-linked history.
- **Agreed:** the administrator who assigned the duty records an agreed amount in whole naira, stored as integer kobo with currency NGN (₦1 to ₦1,000,000), while that duty is current. The amount cannot change afterwards; a wrong amount is withheld and handled outside this record. No rate, rate table or default amount is defined: actual rates are a founder pricing decision.
- **Acknowledged:** the assigned verifier confirms the agreed amount.
- **Approved for payment:** the assigning administrator approves only after every one of the four checks has an administrator-accepted finding made under that same duty. Eligibility is independent of the outcome: an honest "Not established" counts exactly like a positive finding, so payment never rewards a particular result. Returned or unreviewed findings do not count. This is how the rules discourage fabricated or duplicated work: only independently reviewed work earns payment, a source-backed acceptance requires the administrator's own read of the source, and each duty can be compensated once.
- **Withheld:** the assigning administrator can withhold before payment with one structured reason: duplicate submission, fabricated evidence, incomplete work or duty cancelled. Withholding is final for that record.
- **Paid:** after approval, the assigning administrator records that payment was made outside the application with a reconciliation reference (6–40 letters, digits or hyphens). The application moves no money and stores no bank or card details.
- The verifier and the assigning administrator can see the record; owners and other staff cannot. Owners never see what a verifier is paid.

## What does not change

- Compensation never changes a finding, a review result, a check result or publication. `publication_eligible` stays false and compensation state is not an input to any review decision.
- Lifecycle cancellation of a duty does not alter compensation history; approval is impossible without accepted findings, and the administrator withholds with "duty cancelled" where appropriate. Partial-payment rules for cancelled work are a founder fee decision and are not implemented.
- The capability is available only with the existing guarded synthetic findings switch in the owned auth test database; normal mode returns "disabled". No real payment provider, payout, bank detail, rate or real verifier is involved.
- No F22.

## Checks

Backend cases for permissions and roles; agree, acknowledge, approve, pay and withhold, with their ordering; approval refused until all four checks are accepted under the duty (outcome-independent); returned findings not counting; another administrator, the owner and other verifiers refused; amount and reference validation; duty-current requirement for agreement; one record per duty; tamper detection and recovery counting; concurrent duplicate agreement; normal mode disabled; downgrade refusal. Also a browser journey, migration and drift, code and frontend checks, a full backend run, recovery and normal preview restoration.
