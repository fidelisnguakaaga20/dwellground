# F28 second delivery - staff administration and recovery

Status: locally complete and verified on 6 November 2026 (decisions 148-149). This is the remaining F28 M1 scope from SRS 10 ("Privileged administrator: manage staff permissions") and the launch plan's "least-privilege staff administration/recovery, operator handover and support procedures". Local stand-ins only: invitations go to the project's local mail folder, accept only example.com/net/org addresses, and no real staff account, provider or deployment is created.

## Who can do what

- A new permission `staff:manage` belongs only to a sole-role `privileged_administrator` with a current MFA session. Mixed-role accounts do not get it.
- Managed accounts are **operational staff**: accounts whose only role is `administrator`, `property_verifier` or `field_reporter`. Privileged administrators, founder-private, research-analyst, ordinary and mixed-role accounts are never listed or changed here; they stay with the infrastructure-controlled `scripts/provision_staff.py`. This stops one privileged administrator from taking over another, or granting founder-private access.
- Nobody can act on their own account.

## Actions

| Action | Effect |
|---|---|
| Invite | Creates an account with one operational role, no usable password and a 24-hour single-use activation token emailed to the local mail folder. The invitee opens staff setup, chooses a password and sets up the authenticator in one step. |
| Resend invitation | Replaces an unused or expired invitation with a new token; the old token stops working. Only before setup is complete. |
| Change role | Moves the account to a different single operational role. Refused while the person still has open work (verification duties assigned or accepted, open area assignments, reports under their review), so no duty is left with someone no longer allowed to do it. All their sessions end. |
| Suspend / reactivate | Suspension is always allowed, ends every session immediately and shows how much open work they hold so it can be reassigned. Reactivation needs the person to sign in again with MFA. |
| Reset authenticator | For a lost phone: removes the authenticator and backup codes, ends sessions and emails a new 24-hour activation token. The password is kept; the person sets up a new authenticator with password plus token. |

Every action needs a structured reason (`new_staff`, `role_change`, `lost_device`, `security_review`, `policy_review`, `left_team`), the account's expected version (so two administrators cannot overwrite each other) and a request id (so a retried request is not applied twice). Writes are rate-limited per administrator.

## Privacy and audit

- The staff list shows name, email, role, status, whether setup is complete, the invitation expiry, last sign-in time and counts of open work. It never shows tokens, password data, authenticator secrets or backup codes.
- Every action appends a staff event (actor, account, action, reason, previous and new role, version, time). Events are append-only and visible to privileged administrators. Authentication audit gains `staff_invited`, `staff_role_changed` and `mfa_reset` entries without credential data.
- Activation tokens are stored only as SHA-256 hashes, as in F05.

## Handover and support

`docs/STAFF_OPERATIONS.md` is the operator runbook: onboarding, role changes, departures, lost devices, a suspected account takeover, and handing the privileged-administrator duty to someone else. It states that application controls do not protect against someone with database or server access (SRS 730).

## Not included

- Real email providers or real staff onboarding (identity checks, contracts, background checks).
- Creating or changing privileged-administrator, founder-private or research-analyst accounts over HTTP.
- Self-service authenticator recovery without an administrator.
- Deleting staff accounts (closure and deletion are F29).
