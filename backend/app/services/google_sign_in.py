"""Google sign-in for ordinary accounts (SRS-A-002, decision 192).

Server-side OpenID Connect authorization-code flow with PKCE (S256), a random state that
is also held in a short-lived HttpOnly cookie so only the starting browser can finish,
and a nonce. The code is exchanged with Google directly over HTTPS using the client
secret, so the ID token's claims are trusted from that TLS response (OpenID Connect Core
3.1.3.7) and then checked: issuer, audience, expiry, nonce and verified email. Google
accounts are matched only by their stable subject, never by email, and no Google token
is stored.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from anyio import to_thread
from fastapi import HTTPException, Request
from pydantic import SecretStr

from app.core.auth_security import password_matches
from app.core.config import Settings

ATTEMPT_LIFETIME = timedelta(minutes=10)
CONFIRMATION_LIFETIME = timedelta(minutes=5)
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
CALLBACK_PATH = "/api/v1/auth/google/callback"
# Where each purpose sends the browser afterwards: fixed pages only, never a supplied URL.
CONFIRM_PAGES = {
    "landlord": "/account/landlord",
    "phone": "/verify-phone",
    "closure": "/account/closure",
    "privacy": "/account/privacy",
}
SIGN_IN_GOALS = {"landlord": "/account/landlord"}
CLOCK_SKEW = timedelta(minutes=2)


class GoogleFailure(Exception):
    """A sign-in that must end with a plain, non-revealing message."""


@dataclass(frozen=True)
class Claims:
    subject: str
    email: str
    name: str
    auth_time: datetime | None


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def challenge(verifier: str) -> str:
    hashed = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(hashed).rstrip(b"=").decode()


def callback_url(settings: Settings) -> str:
    return settings.auth_link_origin + CALLBACK_PATH


def new_attempt_values() -> tuple[str, str, str]:
    """state, nonce, PKCE verifier: 43-86 URL-safe characters each."""
    return secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(64)


def authorization_url(
    settings: Settings, state: str, nonce: str, verifier: str, purpose: str
) -> str:
    query = {
        "response_type": "code",
        "client_id": settings.google_client_id,
        "redirect_uri": callback_url(settings),
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge(verifier),
        "code_challenge_method": "S256",
    }
    # Decision 235: Google shows its account chooser. For "confirm", max_age asks Google to
    # sign the person in again, but Google often skips that for a browser already signed in.
    query["prompt"] = "select_account"
    if purpose == "confirm":
        query["max_age"] = "0"
    return settings.google_authorization_endpoint + "?" + urlencode(query)


def state_matches(cookie: str | None, state: str | None) -> bool:
    if not cookie or not state or len(state) > 128:
        return False
    return hmac.compare_digest(cookie.encode(), state.encode())


def decode_segment(segment: str) -> dict:
    padded = segment + "=" * (-len(segment) % 4)
    value = json.loads(base64.urlsafe_b64decode(padded.encode()))
    if not isinstance(value, dict):
        raise ValueError("not an object")
    return value


def check_claims(token: str, settings: Settings, nonce: str, now: datetime) -> Claims:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("not a JWT")
        claims = decode_segment(parts[1])
    except ValueError, UnicodeError:
        raise GoogleFailure("token") from None
    audience = claims.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    expiry = claims.get("exp")
    issued = claims.get("iat")
    subject = claims.get("sub")
    email = claims.get("email")
    if (
        claims.get("iss") not in ISSUERS
        or settings.google_client_id not in audiences
        or (isinstance(audience, list) and claims.get("azp") != settings.google_client_id)
        or not isinstance(expiry, int | float)
        or datetime.fromtimestamp(expiry, UTC) <= now - CLOCK_SKEW
        or not isinstance(issued, int | float)
        or datetime.fromtimestamp(issued, UTC) > now + CLOCK_SKEW
        or not isinstance(claims.get("nonce"), str)
        or not hmac.compare_digest(claims["nonce"].encode(), nonce.encode())
        or not isinstance(subject, str)
        or not 1 <= len(subject) <= 255
        or claims.get("email_verified") is not True
        or not isinstance(email, str)
        or not 3 <= len(email) <= 254
    ):
        raise GoogleFailure("claims")
    auth_time = claims.get("auth_time")
    name = claims.get("name") if isinstance(claims.get("name"), str) else ""
    cleaned = "".join(character for character in name if ord(character) >= 32).strip()[:100]
    return Claims(
        subject=subject,
        email=email.strip().lower(),
        name=cleaned if len(cleaned) >= 2 else "DWELLGROUND member",
        auth_time=(
            datetime.fromtimestamp(auth_time, UTC) if isinstance(auth_time, int | float) else None
        ),
    )


async def exchange(request: Request, code: str, verifier: str) -> str:
    """Trade the one-time code for an ID token. Never logs the code or the response."""
    settings: Settings = request.app.state.settings
    if not code or len(code) > 512:
        raise GoogleFailure("code")
    transport = getattr(request.app.state, "google_transport", None)
    try:
        async with httpx.AsyncClient(
            transport=transport, timeout=10, follow_redirects=False
        ) as client:
            response = await client.post(
                settings.google_token_endpoint,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": callback_url(settings),
                    "client_id": settings.google_client_id,
                    "client_secret": settings.google_client_secret.get_secret_value(),
                    "code_verifier": verifier,
                },
                headers={"Accept": "application/json"},
            )
    except httpx.HTTPError:
        raise GoogleFailure("unreachable") from None
    if response.status_code != 200:
        raise GoogleFailure("rejected")
    try:
        token = response.json().get("id_token")
    except ValueError:
        raise GoogleFailure("token") from None
    if not isinstance(token, str) or len(token) > 8192:
        raise GoogleFailure("token")
    return token


async def confirm_identity(request: Request, context, password: SecretStr | None, status=400):
    """The current password, or one fresh Google confirmation, which this action uses up.

    If the action later fails, its transaction rolls back and the confirmation stays.
    """
    if password is not None:
        matches = await to_thread.run_sync(
            password_matches,
            context.user.password_hash,
            password.get_secret_value(),
            limiter=request.app.state.password_limiter,
        )
        if not matches:
            raise HTTPException(status, "The current password is incorrect.")
        return
    confirmed = context.record.google_confirmed_at
    if confirmed is None or confirmed <= datetime.now(UTC) - CONFIRMATION_LIFETIME:
        raise HTTPException(status, "Enter your current password, or confirm it's you with Google.")
    context.record.google_confirmed_at = None
