# F19: pilot coverage and verification scope for review

Prepared 28 October 2026; updated 29 October 2026. **Status: local F19 software implemented and verified; actual coverage and evidence procedures remain unapproved.** See [implementation and limits](F19_PILOT_DECISIONS.md) and [actual verification evidence](progress_tracker.md).

The founder first authorized preparation of concrete coverage/verification rules and a finite M1 plan, selected Dawaki, then continued after the Gwarinpa recommendation; that continuation is treated as acceptance of the planned pair. The later repeated continuation after the concrete implementation approval question authorized the local F19 software contract using synthetic data. It does not approve an evidence procedure or precise operating coverage. Completed local software is now F01-F19; remaining operating decisions below are still open. The [reviewed implementation contract](F19_IMPLEMENTATION_CONTRACT.md) and implementation notes distinguish the rules from actual operating approvals.

References: MASTER_SRS.md sections 8-10, 12-17, 29, 38-45; F16_STRUCTURED_LOCATION.md; F17_VERIFICATION_ASSIGNMENTS.md; F18_PRELIMINARY_REJECTION.md; M1_LAUNCH_PLAN.md.

## Founder decisions: no inferred answers

| Decision | Current answer | Required result |
|---|---|---|
| First FCT neighborhood | Dawaki - selected by the founder on 28 October 2026 | Exact operational boundaries and applicable administrative/locality relationships still need definition |
| Second FCT neighborhood | Gwarinpa - planned pair accepted through the founder's continuation on 29 October 2026 | A bounded initial service area; no automatic inclusion of every extension/estate |
| Initial supported categories | SRS baseline proposes self-contained units, flats and residential houses; actual coverage not approved | Explicit supported property and area-information categories, including exclusions |
| Verification procedure and responsible reviewers | Undecided | Approved, dated procedure, accountable operator, verifier/reviewer responsibilities and evidence requirements |
| Evidence access and retention | Undecided | Approved purpose, access roles, retention/removal and incident/data-request arrangements before real collection |

Selecting a neighborhood name does not settle administrative boundaries, approve every information category, permit outside-FCT coverage, or approve a property. Do not seed real coverage or mark F16's provisional catalog approved while these decisions are absent. Nearby locations outside FCT require a separate explicit coverage decision.

### Second-area recommendation

Recommend Gwarinpa alongside Dawaki, initially concentrating on a small clearly described part that the founder can service. [Villa Afrika's Dawaki area guide](https://www.villaafrika.com/dawaki-district-guide/) describes Gwarinpa as nearby. Proximity is the factual basis; reduced fieldwork travel and easier follow-up are planning expectations, not measured cost savings. A second nearby market can test the same rental workflow without starting with widely separated areas. No current rent levels, tenant demand, inventory volumes, official boundary assignment or revenue advantage are established by this recommendation. Those need founder field knowledge and M0 evidence. This source does not establish authoritative coverage boundaries or grant approval of Gwarinpa.

## Proposed qualification rules

1. M1 accepts owner-direct residential rental listings. Adding landlord capability is not identity or authority verification. Managers/caretakers do not gain admission through an ordinary owner account; representative listings require a separately approved procedure.
2. The selected structured location must fall within the explicitly approved pilot coverage and category. A free-text area label or private address is not proof of coverage. An estate/locality follows an explicitly recorded covered neighborhood relationship, never text similarity alone.
3. Drafts may remain incomplete. Preliminary submissions, correction handling, rejection/resubmission and accepted assignments remain preliminary; none grants eligibility to publish.
4. Unknown, failed, stale, not applicable and passed findings must remain distinguishable under the approved check schema. Not-applicable is allowed only where the procedure explicitly permits it; mandatory publication checks cannot be bypassed through that state.
5. Published inventory must meet every independent gate below for the current property, owner and listing context. Fees or an optional paid service cannot purchase a passed check or override a gate.

## Independent verification and publication gates

| Gate | What it establishes | Still required / not established |
|---|---|---|
| Active owner and verified email/phone | Account eligibility and control of contact channels | Identity, ownership and letting authority are separate; a synthetic challenge is not real-world contact verification |
| Identity review | Review under the specifically approved evidence procedure | Does not prove property-specific letting authority; document types/providers are not selected by this proposal |
| Authority review | Evidence connecting that person to authority to let this particular unit | Not a legal-title clearance, fraud guarantee or reusable approval for other units |
| Completed property visit | Dated observation of the unit and required characteristics | Assignment acceptance, GPS or a photo alone cannot complete it |
| Photo/location and listing-detail review | Reviewed consistency with the current unit and approved disclosure | Malware scanning alone is not factual review; unscanned originals remain private quarantine |
| Complete costs | Required charges disclosed, explicit NGN/integer kobo, zero agency charge | Missing disclosures cannot become zero; payment does not confer approval |
| Fresh availability | Current owner's declaration bound to the current versions | Not a verification result; expiry/rejection/suspension cannot be overridden by reconfirmation |
| Administrator approval | Explicit approval of the exact current reviewable version after all other gates pass | Never self-approval, automatic publication from a field finding, or authority to disclose raw evidence |

SRS operating defaults are seven days for availability, up to 180 days for identity/authority reviews and up to 90 days for a visit, with earlier reassessment for material changes. These are proposed configurable limits, not proof that a check remains valid until its deadline. Capture policy version, completed-at and valid-until for future implemented findings; shortened/withdrawn policies and material changes must be evaluated explicitly. Final exact expiry/transition semantics belong in the agreed implementation contract and tests, not an unreviewed assumption.

Public wording must identify actual checks and dates. It must not imply guaranteed ownership, legal title clearance, or a fraud-proof property. Raw BVN/NIN collection is not a default; this proposal neither requests such values nor approves their collection. Evidence types, providers and processing/retention arrangements remain founder/operator decisions subject to the SRS's required professional review.

## Proposed roles and access boundaries

- Founder/operator selects coverage and approves operating policies. A software staff role does not substitute for that business decision.
- MFA privileged administrators would record approved coverage/policy decisions under a dedicated future permission and audit contract. Existing provisional-catalog management does not imply coverage-approval permission.
- Ordinary owners maintain their private drafts and make declarations; they never approve their own verification or publication.
- Assigned field verifiers would submit scoped findings under the approved consent/checklist procedure. F17's existing reference-only permission does not expose addresses, contact values, evidence or photos.
- Authorized administrators would review findings and make the final exact-version publication decision. F15/F18 triage currently remains restricted to its existing structured allowlist.
- Any expanded evidence/address/contact access needs explicit purpose, scope, fresh authorization, audit and lifecycle revocation in the relevant later batch. Merely writing this proposal adds no permission or endpoint.

## Proposed F19 implementation boundary after agreement

F19 should implement coverage and policy contracts only. It should not attempt all fieldwork, evidence intake, findings or publication in one batch.

- An additive versioned record of the founder-approved coverage decision: selected structured areas, explicit category support/exclusions, policy version/effective dates, actor and decision history. Keep F16's immutable geography and existing retry contracts intact.
- An approved verification-policy reference/metadata contract defining independent check kinds, accountable role responsibilities and validity/reassessment rules, without storing raw identity evidence or treating policy approval as a passed check.
- Explicit unknown/inactive/approved/withdrawn decision semantics. Revocation, narrowing coverage, policy replacement and reapproval must invalidate prior eligibility context; returning to old values must not revive an old decision. Exact transition rules require review before coding.
- Narrow authenticated management and owner-readiness feedback using dedicated backend permissions, expected versions, current lifecycle checks, minimal audit and no-store screens. No new public inventory or staff access to existing private property content.
- Preserve current preliminary review/history semantics. Future eligibility must use the current coverage/policy decision revisions rather than stale booleans. Any change to a current review context must be explicit, versioned and tested without reviving F15-F18 handled work.
- Fail closed when decisions are missing or unsupported; continue allowing private incomplete drafts. Do not label the current F16 catalog as approved without an actual recorded decision.

No real neighborhood entries, policy acceptance, public coverage endpoint, raw evidence collection, scanner/provider activation, final approval/publication, production infrastructure or deployment is authorized by this preparation step.

## Acceptance criteria for a future implemented F19

1. Founder-approved decisions are explicitly recorded; synthetic test coverage never becomes real pilot selection.
2. Public registration and ordinary administrators/verifiers cannot acquire coverage/policy management privileges. Fresh role/MFA, object scope, CSRF/Origin, strict input and quota checks are enforced in FastAPI.
3. Unknown/provisional/out-of-coverage entries and unsupported categories remain ineligible. Boundary/parent relationships are explicit, with no inferred outside-FCT expansion.
4. Version replacement/withdrawal/expiry, conflicting writes, network ambiguity and owner lifecycle changes cannot revive approval or handled preliminary requests. Reads and actions recheck eligibility; no background-job-only gate.
5. Existing owner-private fields, evidence/photo protections, agency-zero cost rules and preliminary review/correction/rejection/assignment boundaries remain intact.
6. Additive migrations/drift, affected backend and browser journeys, full relevant regression and nonempty database/media restoration preserve decision and earlier lifecycle history. Report exact tested code/run boundaries honestly.
7. Document the founder decisions and actual evidence, restore normal local preview and stop at the agreed batch boundary. No deployment or real-provider activation is inferred.

## Preparation result

The original preparation step changed documentation only. Following subsequent implementation authorization, the local F19 software and checks are complete as recorded in the tracker and implementation notes. Dawaki and Gwarinpa remain the planned pair. Approval of operational boundaries and the evidence/role/retention procedure is a separate operating decision, not implied by the names or the completed software. The normal registry remains empty and nothing is published.
