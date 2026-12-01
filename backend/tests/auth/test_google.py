"""Google sign-in for ordinary accounts (SRS-A-002, decision 192).

Google itself is replaced by a stand-in for the code exchange; everything else (state
cookie, attempts, claims checks, accounts, sessions, confirmation) is the real code.
"""

import base64
import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.models.auth import AuthSession, ExternalIdentity, GoogleAttempt, User
from app.services import google_sign_in, privacy_export, retention
from tests.auth.support import PASSWORD, post, register
from tests.auth.test_area_work import tenant_session
from tests.auth.test_lifecycle import administrator
from tests.auth.test_privacy import age_closure, close

pytestmark = pytest.mark.integration
CLIENT_ID = "synthetic-client.apps.googleusercontent.com"
GOOGLE = {
    "google_client_id": CLIENT_ID,
    "google_client_secret": "synthetic-google-secret",
}
STATUS = "/api/v1/auth/google"
START = "/api/v1/auth/google/start"
CALLBACK = "/api/v1/auth/google/callback"
COOKIE = "dwellground_google"


def jwt(claims: dict) -> str:
    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256'})}.{part(claims)}.c2lnbmF0dXJl"


class FakeGoogle:
    """Answers the code exchange with an ID token for the person who "signed in"."""

    def __init__(self):
        self.people = {}
        self.calls = []

    async def exchange(self, request, code, verifier):
        self.calls.append((code, verifier))
        if code not in self.people:
            raise google_sign_in.GoogleFailure("rejected")
        return jwt(self.people[code])


@pytest.fixture
def fake(monkeypatch):
    stand_in = FakeGoogle()
    monkeypatch.setattr(google_sign_in, "exchange", stand_in.exchange)
    return stand_in


def claims(nonce, sub="google-subject-1", email="person@example.com", **extra):
    now = int(time.time())
    return {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": sub,
        "email": email,
        "email_verified": True,
        "name": "Synthetic Google Person",
        "nonce": nonce,
        "iat": now,
        "exp": now + 3600,
        "auth_time": now,
        **extra,
    }


async def begin(client, purpose="sign_in", goal=None):
    query = {"purpose": purpose, **({"goal": goal} if goal else {})}
    response = await client.get(START, params=query)
    assert response.status_code == 303, response.text
    return response


def google_query(response):
    return {
        key: value[0]
        for key, value in parse_qs(urlsplit(response.headers["location"]).query).items()
    }


async def come_back(client, fake, response, code="code-1", person=None, **claim_values):
    query = google_query(response)
    fake.people[code] = person or {**claims(query["nonce"]), **claim_values}
    # Real browsers mark Google's redirect back as cross-site (it comes from accounts.google.com).
    return await client.get(
        CALLBACK,
        params={"state": query["state"], "code": code},
        headers={"Sec-Fetch-Site": "cross-site"},
    )


def landed(response):
    return response.status_code, response.headers.get("location")


def factory(auth_env):
    return async_sessionmaker(auth_env.engine, expire_on_commit=False)


async def test_off_unless_configured_and_settings_fail_closed(auth_env):
    async with auth_env.client() as client:
        assert (await client.get(STATUS)).json() == {
            "enabled": False,
            "linked": False,
            "has_password": True,
        }
        assert (await client.get(START)).status_code == 404
        assert (await client.get(CALLBACK, params={"state": "x", "code": "y"})).status_code == 404
    with pytest.raises(ValidationError):
        Settings(_env_file=None, google_client_id=CLIENT_ID)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **GOOGLE, google_token_endpoint="http://example.org/token")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, google_client_id="bad id<", google_client_secret="s")


async def test_start_sends_state_nonce_and_pkce_and_binds_the_browser(auth_env, fake):
    async with auth_env.client(**GOOGLE) as client:
        response = await begin(client)
        location = urlsplit(response.headers["location"])
        assert f"{location.scheme}://{location.netloc}{location.path}" == (
            "https://accounts.google.com/o/oauth2/v2/auth"
        )
        query = google_query(response)
        assert query["client_id"] == CLIENT_ID and query["response_type"] == "code"
        assert query["redirect_uri"] == "http://127.0.0.1:3000/api/v1/auth/google/callback"
        assert query["scope"] == "openid email profile"
        assert query["code_challenge_method"] == "S256" and query["prompt"] == "select_account"
        assert len(query["state"]) >= 43 and len(query["nonce"]) >= 43
        cookie = response.headers["set-cookie"]
        assert cookie.startswith(f"{COOKIE}={query['state']};")
        assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Max-Age=600" in cookie
        async with factory(auth_env)() as db:
            attempt = await db.scalar(select(GoogleAttempt))
        # Stored hashed; the PKCE challenge matches the stored verifier.
        assert attempt.state_hash == hashlib.sha256(query["state"].encode()).hexdigest()
        assert google_sign_in.challenge(attempt.code_verifier) == query["code_challenge"]
        assert attempt.purpose == "sign_in" and attempt.user_id is None


async def test_new_google_account_signs_in_as_a_verified_tenant_without_a_password(auth_env, fake):
    async with auth_env.client(**GOOGLE) as client:
        response = await come_back(client, fake, await begin(client, goal="landlord"))
        assert landed(response) == (303, "/account/landlord")
        assert "dwellground_session=" in response.headers.get("set-cookie", "")
        me = (await client.get("/api/v1/auth/me")).json()
        assert me["roles"] == ["tenant"] and me["email_verified"] is True
        assert me["full_name"] == "Synthetic Google Person"
        assert (await client.get(STATUS)).json() == {
            "enabled": True,
            "linked": True,
            "has_password": False,
        }
        # The unusable password never signs anyone in.
        assert (await post(client, "logout", {})).status_code == 200
        wrong = await post(client, "login", {"email": "person@example.com", "password": PASSWORD})
        assert wrong.status_code == 401
        # Google again: the same account, matched by subject.
        again = await come_back(client, fake, await begin(client), code="code-2")
        assert landed(again) == (303, "/account")
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(func.count()).select_from(User)) == 1
        assert await db.scalar(select(func.count()).select_from(ExternalIdentity)) == 1


async def test_state_is_single_use_and_bound_to_the_starting_browser(auth_env, fake):
    async with auth_env.client(**GOOGLE) as client, auth_env.client(**GOOGLE) as other:
        started = await begin(client)
        query = google_query(started)
        fake.people["code-1"] = claims(query["nonce"])
        # Another browser (an attacker forcing their own sign-in on a victim) is refused.
        forced = await other.get(CALLBACK, params={"state": query["state"], "code": "code-1"})
        assert landed(forced) == (303, "/login?google=failed")
        assert (await other.get("/api/v1/auth/me")).status_code == 401
        first = await client.get(CALLBACK, params={"state": query["state"], "code": "code-1"})
        assert landed(first) == (303, "/account")
        replay = await client.get(CALLBACK, params={"state": query["state"], "code": "code-1"})
        assert landed(replay) == (303, "/login?google=failed")


@pytest.mark.parametrize(
    "change",
    [
        {"nonce": "wrong-nonce"},
        {"aud": "someone-else.apps.googleusercontent.com"},
        {"iss": "https://evil.example"},
        {"email_verified": False},
        {"exp": int(time.time()) - 3600},
        {"sub": ""},
    ],
)
async def test_bad_tokens_create_nothing(auth_env, fake, change):
    async with auth_env.client(**GOOGLE) as client:
        response = await come_back(client, fake, await begin(client), **change)
        assert landed(response) == (303, "/login?google=failed")
        assert (await client.get("/api/v1/auth/me")).status_code == 401
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(func.count()).select_from(User)) == 0


async def test_cancel_and_unknown_codes_end_plainly(auth_env, fake):
    async with auth_env.client(**GOOGLE) as client:
        query = google_query(await begin(client))
        cancelled = await client.get(
            CALLBACK, params={"state": query["state"], "error": "access_denied"}
        )
        assert landed(cancelled) == (303, "/login?google=cancelled")
        query = google_query(await begin(client))
        unknown = await client.get(CALLBACK, params={"state": query["state"], "code": "nope"})
        assert landed(unknown) == (303, "/login?google=failed")


async def test_matching_email_is_never_merged_and_closed_sign_up_creates_nothing(auth_env, fake):
    async with auth_env.client(**GOOGLE) as client:
        await register(client, "person@example.com")
        response = await come_back(client, fake, await begin(client))
        assert landed(response) == (303, "/login?google=exists")
        assert (await client.get("/api/v1/auth/me")).status_code == 401
    async with auth_env.client(**GOOGLE, self_registration=False) as client:
        response = await come_back(client, fake, await begin(client), email="new@example.com")
        assert landed(response) == (303, "/login?google=closed")
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(func.count()).select_from(ExternalIdentity)) == 0
        assert await db.scalar(select(func.count()).select_from(User)) == 1


async def test_explicit_linking_then_google_sign_in_and_no_second_owner(auth_env, fake):
    async with (
        auth_env.client(**GOOGLE) as owner,
        auth_env.client(**GOOGLE) as other,
        auth_env.client(**GOOGLE) as fresh,
    ):
        await tenant_session(auth_env, owner, "owner@example.com")
        linked = await come_back(
            owner, fake, await begin(owner, "link"), email="different@example.com"
        )
        assert landed(linked) == (303, "/account/security?google=linked")
        assert (await owner.get(STATUS)).json()["linked"] is True
        again = await begin(owner, "link")
        assert landed(again) == (303, "/account/security?google=already_linked")
        # The same Google account cannot be connected to a second DWELLGROUND account.
        await tenant_session(auth_env, other, "other@example.com")
        taken = await come_back(other, fake, await begin(other, "link"), code="code-2")
        assert landed(taken) == (303, "/account/security?google=taken")
        # Signing in with that Google account opens the linked account only.
        signed = await come_back(fresh, fake, await begin(fresh), code="code-3")
        assert landed(signed) == (303, "/account")
        assert (await fresh.get("/api/v1/auth/me")).json()["email"] == "owner@example.com"


async def test_staff_never_use_google(auth_env, fake):
    async with auth_env.client(**GOOGLE) as admin, auth_env.client(**GOOGLE) as browser:
        await administrator(auth_env, admin)
        assert landed(await admin.get(START, params={"purpose": "link"})) == (
            303,
            "/account/security?google=staff",
        )
        admin_id = (await admin.get("/api/v1/auth/me")).json()["id"]
        async with auth_env.engine.begin() as db:
            await db.execute(
                ExternalIdentity.__table__.insert().values(
                    id=admin_id,
                    user_id=admin_id,
                    provider="google",
                    subject="staff-subject",
                    email_at_link="admin@example.com",
                    linked_at=datetime.now(UTC),
                )
            )
        response = await come_back(browser, fake, await begin(browser), sub="staff-subject")
        assert landed(response) == (303, "/login?google=unavailable")
        assert (await browser.get("/api/v1/auth/me")).status_code == 401


async def test_fresh_google_confirmation_allows_one_protected_action(auth_env, fake):
    async with auth_env.client(**GOOGLE) as client:
        await come_back(client, fake, await begin(client))
        refused = await post(client, "privacy/export", {})
        assert refused.status_code == 400
        assert "confirm it's you with Google" in refused.json()["detail"]
        started = await begin(client, "confirm", "landlord")
        assert google_query(started)["max_age"] == "0"
        # An old Google sign-in does not count as confirming now.
        stale = await come_back(
            client, fake, started, code="code-2", auth_time=int(time.time()) - 3600
        )
        assert landed(stale) == (303, "/account/landlord?google=stale")
        confirmed = await come_back(
            client, fake, await begin(client, "confirm", "landlord"), code="code-3"
        )
        assert landed(confirmed) == (303, "/account/landlord?google=confirmed")
        exported = await post(client, "privacy/export", {})
        assert exported.status_code == 200, exported.text
        # Used up by that action.
        again = await post(client, "privacy/export", {})
        assert again.status_code == 400


async def test_turning_on_listing_needs_no_second_confirmation(auth_env, fake):
    # Decision 210: a signed-in Google user turns on listing straight away.
    async with auth_env.client(**GOOGLE) as client:
        await come_back(client, fake, await begin(client))
        enrolled = await post(client, "landlord-enrollment", {"acknowledgement": True})
        assert enrolled.status_code == 200, enrolled.text
        assert "landlord" in enrolled.json()["roles"]


async def test_confirmation_expires_and_needs_the_same_google_account(auth_env, fake):
    async with auth_env.client(**GOOGLE) as client:
        await come_back(client, fake, await begin(client))
        different = await come_back(
            client, fake, await begin(client, "confirm", "privacy"), code="c2", sub="someone"
        )
        assert landed(different) == (303, "/account/privacy?google=different")
        await come_back(client, fake, await begin(client, "confirm", "privacy"), code="c3")
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(AuthSession)
                .where(AuthSession.google_confirmed_at.is_not(None))
                .values(google_confirmed_at=datetime.now(UTC) - timedelta(minutes=6))
            )
        assert (await post(client, "privacy/export", {})).status_code == 400
        unknown = await client.get(START, params={"purpose": "confirm", "goal": "nowhere"})
        assert unknown.status_code == 404


async def test_unlink_needs_a_password_account(auth_env, fake):
    async with auth_env.client(**GOOGLE) as google_only, auth_env.client(**GOOGLE) as owner:
        await come_back(google_only, fake, await begin(google_only))
        blocked = await post(google_only, "google/unlink", {})
        assert blocked.status_code == 409 and "Set a password" in blocked.json()["detail"]
        await tenant_session(auth_env, owner, "owner@example.com")
        await come_back(owner, fake, await begin(owner, "link"), code="c2", sub="owner-sub")
        wrong = await post(owner, "google/unlink", {"password": "Incorrect synthetic password"})
        assert wrong.status_code == 400
        done = await post(owner, "google/unlink", {"password": PASSWORD})
        assert done.status_code == 200
        assert (await owner.get(STATUS)).json()["linked"] is False


async def test_data_download_lists_and_anonymisation_removes_the_link(auth_env, fake):
    async with auth_env.client(**GOOGLE) as client:
        await tenant_session(auth_env, client, "owner@example.com")
        await come_back(client, fake, await begin(client, "link"), email="g@example.com")
        async with factory(auth_env)() as db:
            user = await db.scalar(select(User).where(User.email == "owner@example.com"))
            content = await privacy_export.export(db, user)
        assert [item["google_email"] for item in content["google_sign_in"]] == ["g@example.com"]
        await close(client)
    await age_closure(auth_env, "owner@example.com", 31)
    assert await retention.anonymise_due(factory(auth_env)) == 1
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(func.count()).select_from(ExternalIdentity)) == 0
        assert await db.scalar(select(func.count()).select_from(GoogleAttempt)) == 0


async def test_exchange_posts_the_code_with_pkce_and_never_follows_redirects():
    seen = {}

    def answer(request: httpx.Request):
        seen["body"] = parse_qs(request.content.decode())
        return httpx.Response(200, json={"id_token": "a.b.c", "access_token": "unused"})

    class State:
        settings = Settings(_env_file=None, environment="test", **GOOGLE)
        google_transport = httpx.MockTransport(answer)

    class Request:
        app = type("App", (), {"state": State})

    token = await google_sign_in.exchange(Request, "the-code", "the-verifier")
    assert token == "a.b.c"
    body = {key: value[0] for key, value in seen["body"].items()}
    assert body["code_verifier"] == "the-verifier" and body["code"] == "the-code"
    assert body["grant_type"] == "authorization_code" and body["client_id"] == CLIENT_ID

    def refuse(request):
        return httpx.Response(302, headers={"location": "https://evil.example"})

    State.google_transport = httpx.MockTransport(refuse)
    with pytest.raises(google_sign_in.GoogleFailure):
        await google_sign_in.exchange(Request, "the-code", "the-verifier")


async def test_only_googles_return_may_arrive_cross_site(auth_env):
    cross = {"Sec-Fetch-Site": "cross-site"}
    async with auth_env.client() as client:
        assert (await client.get(START, headers=cross)).status_code == 403
        assert (await client.get(STATUS, headers=cross)).status_code == 403
        assert (await client.get("/api/v1/auth/csrf", headers=cross)).status_code == 403
        # The callback passes the browser check, then needs its own single-use state.
        landed_at = await client.get(CALLBACK, params={"state": "x", "code": "y"}, headers=cross)
        assert landed_at.status_code != 403
