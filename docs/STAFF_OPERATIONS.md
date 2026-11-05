# Staff operations runbook

For the person who holds the privileged-administrator duty. It covers the in-app staff tools from [F28 staff administration](F28_STAFF_ADMIN.md). In this local version, invitations go only to example.com, example.net or example.org addresses in the project's test mail folder. Real staff onboarding needs founder approval of a real email provider, identity checks and staff agreements first.

## Roles in one line each

- **Administrator:** reviews listings and area notes, moderates reports and checks notice deliveries.
- **Property verifier:** performs assigned checks and visits.
- **Field reporter:** writes assigned area observations.
- **Privileged administrator:** manages the three roles above and pilot/policy settings. Created only with `scripts/provision_staff.py` by whoever runs the server.
- **Founder-private:** separate; never granted from the app.

Each staff account holds exactly one of these roles. Use a separate ordinary account for renting or listing.

## Onboarding

1. Confirm who the person is and what they will do, outside the app.
2. Account security → Staff accounts → Invite a staff member. Give their full name, work email and one role.
3. They open the emailed link within 24 hours, choose a password (at least 15 characters) and set up an authenticator app. Ask them to store their eight backup codes somewhere safe.
4. If the link expires, use **Resend invitation**. The old link stops working.

## Changing duties

- Use **Change role** with the reason "Change of duties". It is refused while they still hold open work (verification duties, area assignments or reports under their review). Reassign or finish that work first; the card shows how much is open.
- The person is signed out and signs in again under the new role.

## Lost or replaced phone

1. Confirm the request really comes from the person, by a call or in person. Never act on an email alone.
2. **Reset authenticator** with the reason "Lost or replaced phone". Their old authenticator and backup codes stop working and they are signed out.
3. They open the new emailed link and set up a new authenticator with their existing password.
4. If they also forgot their password, they use "Forgot password" first, then the setup link.

## Someone leaves the team

**Suspend** with the reason "Left the team". They are signed out at once. Then reassign any open work shown on their card. Accounts are not deleted here; deletion and retention rules belong to F29.

## Suspected account takeover

1. **Suspend** at once with the reason "Security concern". This ends every session.
2. Review their recent actions under Account security → audit, and their staff history.
3. Before reactivating, reset their authenticator and ask them to change their password.
4. Record what happened and what was done, outside the app.

## Handing over the privileged-administrator duty

1. The server operator creates the new privileged administrator with `scripts/provision_staff.py`. The app cannot do this, so no in-app account can take over another privileged administrator.
2. The new holder sets up their authenticator and confirms they can open Staff accounts.
3. Removing the previous holder's access is a server-operator task. No guarded tool for it exists yet; it is listed as open work for production readiness (F30). Until then, record the handover and keep the previous holder's authenticator under the operator's control.

## Limits

These controls protect against misuse inside the app. They do not protect against someone with access to the database, the server or its backups (SRS 730). Server access must be limited to named operators, with its own MFA and access log, before a real pilot.
