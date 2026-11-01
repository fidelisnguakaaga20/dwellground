# F05 — staff MFA and permission foundations

The founder authorized the next SRS stage on 26 October 2026: “continue next stage base on srs”. F05 continues the accounts stage (§10–11, §35–38, §41 and §43) after F04. Scope is local synthetic staff provisioning, authenticator MFA, single-use backup codes, protected sessions, permission guards, basic screens, migrations, security checks and tests. Property modules, production, real messages, public staff registration, role administration and account-lifecycle workflows are outside this batch.

## Provisioning boundary

There is no HTTP staff-create, role-grant or invitation endpoint. Public registration still grants only tenant capability and rejects injected roles/verification fields. `scripts/provision_staff.py` can create only a new synthetic example-domain account, with one explicit M1 staff role, in `dwellground_dev` on the workspace-owned cluster at 127.0.0.1:55432. It checks the actual database name, data directory, known tables and migration head before asking for a hidden password or writing records. `--check` verifies that boundary without creating an account. Existing accounts are never promoted or overwritten. Research-analyst provisioning remains M2 work.

The local owner chooses the role explicitly. This is an infrastructure-controlled development tool, not a production staff-approval process or ordinary-administrator permission. Database/filesystem operators remain trusted: application permissions do not protect against all infrastructure compromise. Real staff onboarding must define approvals, identity checks, role assignment, separation of duties, revocation, audit and secure invitation delivery before public operation.

The command stores a 256-bit activation token only in ignored `.local/staff-invites`; PostgreSQL stores its SHA-256 verifier and a 24-hour expiry. Passwords are entered twice through hidden input and hashed with the existing Argon2id settings. No password or activation token is printed. The account's contact-verification flags remain unverified; no real identity/email/phone verification is claimed. Account creation, role assignment, invitation and minimal audit event are transactional. File creation precedes database commit, so a failed commit can leave an unusable local invitation, consistent with the earlier local-sink limitation.

## Enrollment

POST `/api/v1/auth/mfa/enrollment/start` requires an anonymous CSRF session, allowed Origin, email, correct password and a valid matching activation token. It rejects unknown/inactive/ordinary accounts, expired/consumed invitations and already confirmed factors with a generic credential/setup error. IP/account quotas commit independently of credential decisions.

The response discloses a fresh authenticator seed and provisioning URI only for that setup, with an opaque enrollment identity and fifteen-minute expiry. It does not authenticate the browser. The seed is encrypted with Fernet authenticated encryption under a separate generated `DWELLGROUND_MFA_ENCRYPTION_KEY`, preserved in ignored `backend/.env`. The database stores only ciphertext. The key must be protected and recoverable independently of the database; production key rotation and operational recovery are later work. Missing configuration or failed decryption prevents staff authentication.

POST `/auth/mfa/enrollment/confirm` requires the same anonymous session, enrollment identity and a valid six-digit TOTP. Five failed confirmation attempts exhaust that setup; attempts persist even when the response is an error. Restarting setup requires the password/token again and remains subject to quotas. Expired setup or invitation, disabled accounts, changed roles and confirmation from another session are denied. Restart replaces only an unconfirmed factor; confirmed factors cannot be overwritten through this flow.

Successful confirmation consumes the invitation, confirms the factor, records the accepted time counter, generates eight single-use backup codes, revokes older authenticated sessions and rotates the anonymous cookie into a fully authenticated staff session. The backup codes are disclosed in this response only; PostgreSQL stores SHA-256 verifiers of random 128-bit codes. There is no retrieval endpoint. Loss of this response does not disable the authenticator; backup-code regeneration and factor replacement are deferred workflows.

## Staff login and sessions

POST `/auth/login` retains ordinary-account behaviour and accepts an optional `mfa_code`. Every staff capability, including mixed ordinary/staff roles, requires a confirmed factor and either a fresh authenticator code or one unused backup code, in addition to the password. Email/phone verification, an invitation, Remember Me, a recovery URL or a client-supplied privilege flag cannot substitute for MFA. The ordinary email/password-recovery workflows continue to exclude staff accounts.

PyOTP implements TOTP with a 30-second interval, six digits and at most one time step of clock drift in either direction. User/factor locks serialize verification. A stored last accepted counter rejects replay, including concurrent reuse. A backup code is marked used within the login transaction, so concurrent submissions have only one winner. Existing committed login quotas also cover wrong/missing/replayed MFA. Invalid codes use the existing generic credential failure.

Staff sessions have a twelve-hour absolute and fifteen-minute idle lifetime. Remember Me is ignored for staff; no persistent thirty-day staff cookie is issued. Every authenticated request rechecks active account state, current role fingerprint, MFA proof and confirmed-factor existence. Staff lifetime limits remain authoritative even if a stored timeout is accidentally looser. MFA proof predating factor enrollment is rejected. Ordinary sessions also carry role fingerprints, so adding/changing privileges cannot silently upgrade an old session. Future approved role/status-management operations must explicitly revoke sessions; direct database operators remain outside application privilege enforcement, and restoring a prior role snapshot is not an implemented revocation procedure.

Migration `0005_staff_mfa` revokes pre-existing authenticated sessions on upgrade because they have no trustworthy role fingerprint. Downgrade likewise revokes authenticated sessions, removes F05-only audit actions and drops factor/invitation/backup-code tables. Those data cannot be recovered by upgrading again. Rollback checks operate only on guarded synthetic test databases.

## Permission checks and audit privacy

GET `/auth/security` returns only the current account's roles, current permissions and MFA-session state. Backend permission guards are authoritative; hiding frontend controls is not access control.

| Capability | Roles |
|---|---|
| Own account/security | Any recognized authenticated role |
| Staff access foundation | Explicit staff roles with completed MFA |
| Read authentication audit | Administrator or privileged administrator with MFA |
| Founder-private capability foundation | Explicit founder-private role only; never inherited from either administrator role |

The founder-private capability is a permission foundation, not an implemented investment/land workspace. No private business module or staff-role assignment API is added.

GET `/auth/security/audit` enforces administrator authorization, excludes founder-private actors, and returns only event identity, user identity, action and UTC timestamp. No emails, credentials, seeds, tokens, code verifiers or private business payloads are exposed. Pagination defaults to twenty, maximum one hundred. Field reporters, verifiers, researchers, tenants and founder-only accounts do not receive administrative audit access merely by being staff. Minimal new audit actions record provisioning, setup start, successful enrollment and backup-code use.

## Local UI and limits

`/staff-setup` supports manual authenticator-key enrollment and one-time display of backup codes. Seeds, passwords, activation tokens and backup codes are not placed in URLs, browser persistent storage or external QR/image services. Submitted password/token inputs are cleared; sensitive setup state is cleared on leaving/restoring the page. Auth API responses and setup/security pages are no-store. `/account/security` shows the current session state and the guarded authentication-audit view only when permitted. Account contact-verification controls remain ordinary-account workflows.

Setup request limits default to twenty/IP and five/account per fifteen minutes. Confirmation defaults to thirty/IP per fifteen minutes, plus the five-attempt setup limit. Existing login rate limits remain in force. These use independent database transactions before account-locking transactions, avoiding acquisition of a second connection while holding the first.

Local HTTP remains an explicitly loopback-only prototype exception. Production requires HTTPS, key management/recovery, staff approval/role administration, factor replacement and compromise handling, backup-code regeneration, privileged password recovery, notification/monitoring policy and the unresolved legal/privacy/retention work. TOTP is not phishing-resistant; future production authenticator assurance needs its own review. There is no deployment, real messaging, purchase or property implementation in F05.

Primary references: [PyOTP security checklist](https://pyauth.github.io/pyotp/), [Fernet authenticated encryption](https://cryptography.io/en/stable/fernet/), [OWASP MFA and recovery guidance](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html).
