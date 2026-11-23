# Google sign-in (SRS-A-002, decision 192)

Ordinary accounts (tenants and landlords) may sign in or sign up with Google. Staff never can. Email and password stay available.

## How it works

- **Off until configured.** Google sign-in is on only when both `DWELLGROUND_GOOGLE_CLIENT_ID` and `DWELLGROUND_GOOGLE_CLIENT_SECRET` are set. Otherwise the button is hidden and the start address answers 404.
- **Server-side OpenID Connect.** The browser goes to `/api/v1/auth/google/start`; the API sends it to Google with a random `state`, a `nonce` and a PKCE S256 challenge. The `state` is also put in a short-lived (10-minute) `HttpOnly` cookie, so only the browser that started can finish. The callback exchanges the code with Google directly over HTTPS using the client secret, then checks the ID token's issuer, audience, expiry, nonce and `email_verified`. No Google script runs on our pages.
- **Single use.** Each attempt is stored hashed with its purpose and expiry and can be used once.

## Accounts

- **Linking is explicit.** A Google account is remembered by its stable Google ID (`sub`), never by email. A first Google sign-in whose email already belongs to a DWELLGROUND account is refused with "sign in with your password, then connect Google in Account security". Nothing is merged silently.
- **New accounts** are created by Google sign-in only when sign-up is open (it is closed in the live test). They are tenants with the email marked verified (Google verified it) and no usable password.
- **Connect and disconnect** from Account security while signed in. Disconnecting needs the account password, so nobody is locked out.
- **Staff** accounts cannot connect Google, and a Google sign-in never creates or opens a staff session.
- Suspended and closed accounts cannot sign in with Google, the same as with a password.

## "Confirm it's you"

Actions that ask for the current password (turn on listing, phone verification, data download, account closure) also accept a fresh Google confirmation: the person signs in at Google again (`max_age=0`), and the session may then make one such action within 5 minutes. The confirmation is used up by that action.

## Privacy

- Stored: the Google ID, the email Google reported when linking, and when it was linked. Not stored: Google tokens.
- Included in the data download; deleted when the account is anonymised. Unfinished sign-in attempts are deleted after a day.
- Google learns that the person signed in to DWELLGROUND. The privacy notice must say so before real users use it.

## Founder step to switch it on

Create an OAuth client ("Web application") in Google Cloud Console with the redirect address `https://dwellground.com/api/v1/auth/google/callback`, then put the client ID and secret in the server's ignored live-test settings. No cost. Until real sign-up opens, only accounts already connected to Google can use it.
