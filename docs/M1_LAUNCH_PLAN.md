# M1 launch plan: proposed F19-F32 endpoint

Prepared 28 October 2026 following the founder's launch-endpoint question and instruction to continue preparing F19. This is a planning proposal derived from MASTER_SRS.md sections 8, 12-23, 29, 37-45. It is not an amendment making later modules prerequisites, authorization for every remaining batch, or deployment permission.

## Endpoint and present status

- The endpoint is the **controlled M1 rental and focused area-guide pilot in two selected FCT neighborhoods**, not nationwide operation or all M2/M3 modules.
- **Status on 12 November 2026, in plain words:** F01-F30 are built and verified on this laptop with made-up data (their M1 local scope). **F31**, the final M1 acceptance check, is in progress: the requirements checklist, 360 px/accessibility checks on every page and the load-test tool are done; the search fix for defect D10 ([F31_PUBLIC_INDEX.md](F31_PUBLIC_INDEX.md)) is built and passed the full release check; the repeat load test ran (no errors at 11 requests a second on this laptop, search p95 0.4 s; the full SRS 40 rate needs a real server); the founder rehearsal launcher and script ([FOUNDER_REHEARSAL.md](FOUNDER_REHEARSAL.md)) passed the full release check. **The M1 software is finished.** The founder's own rehearsal (keyboard and screen-reader checks) is the last F31 step. **F32**, the controlled pilot, needs founder decisions rather than more software: hosting, real email/SMS providers, staff, legal/privacy review and the go-live date (see "Gates that software cannot supply" below). Actual results and verification limits remain in progress_tracker.md.
- Earlier status notes, kept for history. **F01-F20 are completed local development batches.** F20 is verified with generated fixtures; real operating/privacy/access/retention approvals, collection and providers remain separate launch gates.
- (28 October-1 November 2026) **F21-F32 were twelve unfinished software/release batches.** All five F20 deliveries, including [temporary staff image access](F20_TEMPORARY_STAFF_ACCESS.md), are locally verified. The bounded [first F21 visit-consent delivery](F21_VISIT_CONSENT.md) is locally verified; The bounded [second F21 preliminary-findings delivery](F21_VERIFIER_FINDINGS.md) is also locally verified. The bounded [third F21 visit-photo permission/quarantine delivery](F21_VISIT_PHOTO_QUARANTINE.md) is locally verified. The [fourth F21 retained visit-photo scanning delivery](F21_VISIT_PHOTO_SCANNING.md) is locally verified. The [fifth F21 private visit-photo derivative delivery](F21_VISIT_PHOTO_DERIVATIVES.md) is locally verified. The [sixth F21 temporary visit-photo viewing delivery](F21_VISIT_PHOTO_ACCESS.md) is locally verified. F21 remains in progress pending positive visit findings, independent administrator review/corrections/approved outcomes and compensation metadata. Normal scheduling/collection/readers and actual scanner/providers remain disabled. This does not move the F32 endpoint or authorize later batches/deployment; missing real approvals and M0 evidence must be resolved before dependent operation and pilot release.
- F32 is a proposed pilot endpoint, not a delivery-date promise or a guarantee that release conditions will be satisfied. No fixed last F number existed in SRS v4.0.
- Do not add unrelated features before M1. A discovered defect belongs to its affected scope. If a safety/dependency finding requires splitting, merging or reordering a batch, record the reason, remaining requirements and revised endpoint explicitly with the founder; do not silently extend the sequence or reduce acceptance criteria to preserve a number.

## Proposed bounded sequence

**F26 status, 2 November 2026 (decision 124):** both written area-guide deliveries are locally complete and verified, including reporter assignments, public corrections, and dispute and corroboration labels. F26's M1 local software scope is complete; real areas, reporters and review periods still need founder approval.

**Order change, 1 November 2026 (decision 119):** the founder moved F26 ahead of the remaining F21 and F22 work, after the sixth F21 delivery's verification. Its M1 content and the F32 endpoint are unchanged, numeric commute times and fares stay M2, and F21 and F22 are still required before any listing can be published. Batch numbers are kept. See [the F26 contract](F26_AREA_GUIDES.md).

| Batch | Scope | Completion evidence required |
|---|---|---|
| F19 | Pilot coverage and verification contract | Local decision-control software verified with synthetic decisions; see F19_PILOT_DECISIONS.md and tracker. Dawaki/Gwarinpa are the planned pair. Actual boundary/category/procedure approvals remain operating gates, not completed checks or published coverage. |
| F20 | Private evidence and photo-review foundation | Explicit evidence permissions, bounded private intake, scanner integration, private safe derivatives, access/retention contract and unauthorized-access/failure tests. Real collection/scanner activation needs its own approved operating arrangements. |
| F21 | Field visits and independent check findings | Assignment checklists, consent/scheduling boundaries, evidence references, findings, dates/expiry, corrections and administrator review. Record compensation/payment status where applicable without handling tenant funds. Acceptance of a task never implies a completed check. |
| F22 | Approval, publication and expiry | Exact-version administrator decisions, minimal approved public projection, material-edit withdrawal, suspension, rented/withdrawn actions, freshness/reminders and eligibility enforced on reads even if jobs fail. Every independent publication prerequisite is tested. |
| F23 | Public rental discovery | Supported-area browsing, search/filtering, safe detail pages and saved items. No exact private addresses/contact/evidence leaks; incomplete, unapproved or stale offers excluded. |
| F24 | Enquiries and controlled contact sharing | Question/response/status workflow, participant authorization, current owner choices and fresh eligibility, quotas, audit and notifications. No unrestricted contact directory or real-time chat. |
| F25 | Viewing requests | Request/accept/decline/cancel workflow, guarded address/contact release, scheduling and dated outcomes. Consent, lifecycle/expiry and concurrent-action tests pass. |
| F26 | Focused neighborhood guides | Supported M1 observation categories, sources/dates/confidence, contributor submissions, editorial review, corrections and unmistakable stale/unknown labels. No fabricated observations or M2 commute predictions. |
| F27 | Reports, outcomes and moderation | Complaints/corrections, separate enquiry/viewing/rental events, clearly labelled self-reports, operational queues and support/quality workflows. Payment or feedback cannot override verification. |
| F28 | Delivery and remaining staff operations | Reliable email/phone/reminder delivery, retry/failure visibility, least-privilege staff administration/recovery, operator handover and support procedures. Provider activation/purchases/real messages need explicit authorization. |
| F29 | Privacy and retention fulfillment | Approved category-specific retention, access/correction/closure/deletion handling, justified minimal audit/invalidation, media and backup handling, and tested fulfillment without reviving handled reviews. Planning/privacy safeguards must already govern earlier development; real data cannot wait until F29 for approval. |
| F30 | Production-readiness preparation | Reproducible release/CI configuration, secure-origin/storage/scanner deployment design, secrets/least privilege, monitoring/alerts, budget, incident runbooks and off-device restoration plan with appropriate verification. Provisioning, costs and public exposure remain separately authorized. |
| F31 | Complete M1 acceptance and founder rehearsal | Traceable M1 requirements checklist; security, accessibility, mobile, provider-failure, concurrency, performance, migration and recovery evidence; synthetic owner/tenant/staff journeys and explicit record of outstanding defects. No material release blockers. |
| F32 | Authorized controlled pilot | Founder release decision, approved areas/policies/staff/providers, consented current inventory and area observations, reachable secure origin, physical-device checks, recovery/incident/support readiness and measured pilot operation. No automatic deployment from a batch number. |

These are proposed scopes, not claims that each can be completed in one sitting. Security, meaningful tests, accessibility, recovery compatibility and documentation are required throughout, not deferred to F31. Each implemented batch must retain its actual migration, checks, failure evidence and stop/report boundary.

## Gates that software cannot supply

| Decision/evidence | Needed before |
|---|---|
| Founder names the two FCT neighborhoods and supported categories | Real inventory/area collection and coverage approval; Dawaki and Gwarinpa are the planned pair, operational boundaries/categories still undecided |
| Approved verification procedure, accountable reviewers, consent/access rules and evidence-retention schedule | Real evidence collection or expanded staff access; currently undecided |
| Legal operator, processing arrangements, privacy notice/terms and incident/data-request procedures | Real personal-data collection/public operation; not established by this plan |
| M0 supply/demand evidence, legitimate current listings, useful dated observations, staff/support capacity | Pilot release decision; no fabricated validation metrics |
| Hosting budget, provider/scanner arrangements and secure storage/recovery | Their activation and production provisioning |
| Explicit deployment and release instruction | Any public deployment or controlled public pilot |

Synthetic development may proceed within a separately agreed scope while operating choices are unresolved, but missing choices must remain missing: no auto-approved areas, fake verification, self-approval, fabricated inventory or claims of live delivery.

## Excluded from the first-pilot endpoint

M2/M3 land research, richer comparisons/maps/transport tools, founder-private workspace, subscriptions and expansion remain later decisions. Native apps, nationwide launch, rent/deposit custody, escrow, financing and AI price predictions are not required to reach M1. The optional assisted-listing commercial experiment is not a prerequisite; if selected, quote/acceptance/payment/cancellation requirements need a separate explicit scope. Basic tenant rental discovery/enquiries and standard owner listings remain free under the SRS baseline.

## Release decision

Launch is assessed against SRS requirements and actual operating evidence, not the number of batches or tests. A release checklist must map every mandatory M1 requirement to implementation and verification evidence and identify each founder operating decision. F32 remains unavailable while required gates fail. No launch-readiness percentage is inferred from F18 completion.
