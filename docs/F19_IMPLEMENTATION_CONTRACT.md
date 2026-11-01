# F19 reviewed implementation contract

Prepared 29 October 2026. **Local software implementation verified; actual operating approvals pending.** Dawaki and Gwarinpa are the planned pair following the founder's continuation after the recommendation. Their operational boundaries and coverage categories are not yet approved. This contract does not approve collection or access to real evidence.

**Implementation authorization:** The founder's repeated continuation after the concrete implementation question authorized local F19 software work using synthetic data. Consult [F19's implementation notes](F19_PILOT_DECISIONS.md) and the progress tracker for the actual results and documented refinements. This still supplies no real operating approval or authorization for F20.

Read with [the F19 scope](F19_PILOT_AND_VERIFICATION_SCOPE.md), [the M1 launch plan](M1_LAUNCH_PLAN.md) and [SRS v4.0](MASTER_SRS.md), especially sections 12-17, 29 and 39-45.

## Proposed software batch in plain language

1. Add a restricted staff screen to record the pilot's supported areas/categories and references to the operator's approved verification and privacy procedures. Only a fresh MFA-authenticated privileged administrator has this dedicated permission. Existing catalog management and triage permissions do not grant it.
2. Keep those decisions versioned and auditable. A draft or missing decision is not approval. Record who entered each decision, when it takes effect, when it expires and what it replaces. Do not collect names, document images, private addresses or contact values through this screen.
3. Show owners whether their selected area/category is supported and which verification requirements still remain. Coverage support never verifies an owner or property and never publishes a listing.
4. Keep completed checks separate: contact control, identity, property-specific letting authority, visit, photo/detail review, costs, availability and final administrator approval. F19 records the applicable policy, not completed evidence findings.
5. Changing, withdrawing or expiring a decision cannot silently restore older eligibility. Reverting values creates a new revision. Existing rejection, correction and assignment history stays handled or historical until the existing explicit actions permit a new request.
6. Use synthetic tests only. Keep the normal development registry empty; do not seed Dawaki/Gwarinpa as approved database entries, activate a provider/scanner, expose files, publish inventory or deploy.

## Data and permission contract

The implementation should use explicit PostgreSQL migrations and a backend service owning all eligibility decisions. Do not put authoritative rules in React.

Maintain a current pilot decision and append-only decision history. The exact tables/indexes are an implementation choice, but the data must express:

| Field group | Required meaning |
|---|---|
| Identity and revision | Stable pilot reference, strictly increasing revision, expected revision on writes, source/replacement links |
| Structured coverage | Exactly the selected approved neighborhood references for an approved two-area pilot; explicit supported property types/information categories; locality inclusion must follow an explicitly defined parent scope |
| Operating references | Bounded internal references to the actual dated coverage/boundary decision, verification procedure, responsible-role procedure and privacy/retention arrangement; no pasted evidence or document contents |
| Time and state | Draft, approved or withdrawn; explicit effective-from/valid-until for approved decisions; UTC persistence and Africa/Lagos display |
| Accountability | Authenticated staff actor and timestamp for each transition; minimal action metadata without private document/address/contact values |

An internal reference is a pointer to an approved operating record, not proof that its contents are sufficient. Policy approval does not substitute for lawful processing arrangements or actual review. A staff checkbox cannot constitute a completed identity/authority/visit check. Operators remain responsible for the referenced procedures.

The application must distinguish a genuinely approved operating record from a synthetic test fixture. Normal configuration/data must not contain synthetic approvals. Test setup remains confined to the existing guarded project-owned test database. There is no plan to reuse another application's infrastructure or secrets.

## Proposed state transitions

| Existing decision | Requested action | Result |
|---|---|---|
| None | Save draft with expected revision zero | First draft revision, not coverage approval |
| None | Record a prior complete operator approval | Refined implementation permits the same complete fields, dedicated permission, dates and audit requirements as a replacement; no empty draft is treated as an independent approval |
| Any known state | Save a new draft against the current revision | New revision; earlier approved context is no longer current |
| Draft or withdrawn | Record an approved replacement | Allowed only with a current expected revision, complete operating references, explicit selected structured coverage/categories and valid dates; a new revision is always created |
| Approved | Change scope, procedures or dates | Create a replacement revision; no in-place modification of historical approvals and no implied extension |
| Approved | Withdraw | New withdrawn revision with an audit reason; no old revision becomes active again |
| Any state | Replay a stale expected revision | Conflict; reload and explicitly decide the next action |
| Approved at/after its deadline | Read eligibility | Expired/ineligible even if a worker is stopped; no database mutation needed to enforce time |

Approval records a prior explicit operating decision. No real approval is supplied by the current conversation. An unknown required value cannot be interpreted as zero, refusal, not applicable, unlimited coverage or an infinite validity period. Expired decisions require an explicit new decision; merely reopening the screen cannot renew them.

Use immutable history and a monotonic invalidation revision so replacing or erasing data cannot make an earlier handled submission/approval current. Downgrades must refuse to discard nonempty decision history. Define the concrete transactional lock order before implementing writes, preserving existing user/owner/property locks and avoiding cycles with global decision reads.

## Owner feedback and existing workflows

- Draft creation/editing remains available within current owner permissions. Unsupported or unknown coverage does not erase private work.
- Owner coverage feedback returns only the relevant supported/ineligible state, current decision revision and safe explanation. It does not expose staff identity, internal procedure references, other owners' properties or private evidence.
- F19 must explicitly version any change to the preliminary review context. A coverage/policy revision change may invalidate the context; it must not rewrite a rejected request as unhandled or silently restore corrections/assignments.
- Keep preliminary submission criteria distinct from final publication conditions. Adding coverage does not mark identity, authority, visit, photographs or administrator approval complete.
- Every future publication/enquiry/contact/viewing gate must read the applicable current decision and server time. A cached boolean or job-generated status is not authoritative.
- Retain no-store private responses, network-only service-worker behavior, explicit reload after uncertain writes and no offline mutation replay.

## Required checks for implementation

- Permissions: anonymous, ordinary owner, ordinary administrator, verifier, mixed roles, missing/stale MFA and suspended/closed sessions cannot manage pilot decisions. Own-property feedback remains isolated across owners.
- Inputs and hierarchy: malformed/extra fields, unsupported categories, fewer/more/duplicate areas, wrong node kinds/parents, absent operating references and invalid dates fail safely. A textual place name never grants official coverage or outside-FCT expansion.
- State and concurrency: initial creation, stale/repeated writes, simultaneous staff decisions, transaction rollback, committed-but-unacknowledged writes, effective-time/expiry boundaries, withdrawal/reapproval and reverted values are tested against the actual PostgreSQL database.
- Context and history: prior rejected/corrected submissions, cancelled duties, owner edits/archive/closure and availability expiry cannot revive earlier decisions. Future erasure must preserve the minimum invalidation boundary.
- Recovery: migration/drift and downgrade preservation; nonempty registry/history restoration alongside earlier review/assignment/media records; offline snapshot validation checks historical integrity before success.
- Browser: dedicated privileged staff screen, blocked ordinary access, owner readiness feedback, narrow viewport, focus/restored-navigation checks, no private browser persistence and lost-response recovery.
- Regression: run the affected tests and the required project regression checks, disclose any failed/interrupted/skipped run, update the tracker and restore the normal loopback preview. No new tests are claimed by this document.

## Stop and operating decisions

F19 should stop after its implemented contract and checks are reported. F20-F32 remain separately scoped. Implementation can be developed and tested with synthetic decisions while actual operating references remain absent; that does not complete the real operating approval gate.

Before real coverage/evidence can be used, the founder/operator still needs a precise service boundary for each selected area, supported categories, accountable reviewers and the actual approved evidence/access/retention procedures. This document does not select identity-document types, retention durations, providers or legal arrangements on the founder's behalf.
