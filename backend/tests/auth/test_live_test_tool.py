"""F30: live-test database and invited tester accounts (decision 166)."""

import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select

from app.models.auth import AuthSession, User, UserRole
from tests.auth.support import login
from tests.auth.test_retention import factory

pytestmark = pytest.mark.integration
SCRIPT = Path(__file__).resolve().parents[3] / "scripts/live_test.py"
APP = "postgresql+asyncpg://dwellground_live_app:unused-a@127.0.0.1:15432/dwellground_live_test"
OWNER = "postgresql+asyncpg://dwellground:unused-b@127.0.0.1:15432/dwellground_live_test"


def tool():
    spec = importlib.util.spec_from_file_location("live_test_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_settings_file_gains_only_what_is_missing_and_keeps_keys():
    script = tool()
    first = script.env_values(script.env_update("# live test\n", APP, OWNER))
    assert first["DWELLGROUND_ENVIRONMENT"] == "live_test"
    assert first["DWELLGROUND_SELF_REGISTRATION"] == "false"
    assert first["DWELLGROUND_LOCAL_MAILBOX"] == ".local/live-test/mail"
    Fernet(first["DWELLGROUND_MFA_ENCRYPTION_KEY"].encode("ascii"))
    content = script.with_values("", first)
    again = script.env_values(script.env_update(content, APP, OWNER))
    assert again == first


def test_address_accepts_only_a_public_https_origin():
    script = tool()
    values = script.env_values(script.address_update("", "https://quiet-river.example.org/"))
    assert json.loads(values["DWELLGROUND_AUTH_ALLOWED_ORIGINS"]) == [
        "https://quiet-river.example.org"
    ]
    assert values["DWELLGROUND_AUTH_LINK_ORIGIN"] == "https://quiet-river.example.org"
    for bad in (
        "http://quiet-river.example.org",
        "https://127.0.0.1:3000",
        "https://localhost",
        "https://quiet-river.example.org/path",
        "https://user:secret@quiet-river.example.org",
        "quiet-river.example.org",
    ):
        with pytest.raises(ValueError, match="public HTTPS address"):
            script.address_update("", bad)


def test_check_lists_the_missing_address_then_passes(tmp_path):
    script = tool()
    env = tmp_path / "live-test.env"
    env.write_text(script.env_update("", APP, OWNER), encoding="utf-8")
    found = script.problems(env)
    assert found and "public HTTPS address" in found[0]
    assert "unused-a" not in " ".join(found)
    env.write_text(
        script.address_update(env.read_text(encoding="utf-8"), "https://quiet-river.example.org"),
        encoding="utf-8",
    )
    assert script.problems(env) == []


def test_stored_database_setting_must_be_the_live_test_application_role():
    script = tool()
    assert script.stored_app_password(f"DWELLGROUND_DATABASE_URL={APP}\n") == "unused-a"
    assert script.stored_app_password("") is None
    for wrong in (OWNER, APP.replace("live_test", "dev"), "not a url at all"):
        with pytest.raises(RuntimeError, match="unexpected") as failure:
            script.stored_app_password(f"DWELLGROUND_DATABASE_URL={wrong}\n")
        assert "unused" not in str(failure.value)


def test_owner_address_comes_only_from_development_settings(auth_env):
    script = tool()
    with pytest.raises(RuntimeError, match="development settings"):
        script.owner_url(auth_env.settings())


async def test_invited_testers_are_verified_tenants_who_can_sign_in(auth_env):
    script = tool()
    async with factory(auth_env)() as database, database.begin():
        first = await script.create_testers(database, 2)
    async with factory(auth_env)() as database, database.begin():
        more = await script.create_testers(database, 1)
    assert sorted(first) == ["tester-01@example.org", "tester-02@example.org"]
    assert list(more) == ["tester-03@example.org"]
    async with factory(auth_env)() as database:
        users = (await database.execute(select(User).where(User.email.in_(first)))).scalars()
        assert all(user.email_verified_at is not None for user in users)
        roles = (await database.execute(select(UserRole.role))).scalars().all()
        assert roles == ["tenant"] * 3
    async with auth_env.client() as client:
        email = "tester-02@example.org"
        response = await login(client, {"email": email, "password": first[email]})
        assert response.status_code == 200


async def test_reset_gives_a_new_password_and_ends_sessions(auth_env):
    script = tool()
    async with factory(auth_env)() as database, database.begin():
        created = await script.create_testers(database, 1)
    email, old = next(iter(created.items()))
    async with auth_env.client() as client:
        assert (await login(client, {"email": email, "password": old})).status_code == 200
    async with factory(auth_env)() as database, database.begin():
        new = await script.reset_tester(database, email)
    async with factory(auth_env)() as database:
        open_sessions = await database.scalar(
            select(func.count()).select_from(AuthSession).where(AuthSession.revoked_at.is_(None))
        )
        assert open_sessions == 0
    async with auth_env.client() as client:
        assert (await login(client, {"email": email, "password": old})).status_code == 401
        assert (await login(client, {"email": email, "password": new})).status_code == 200
    async with factory(auth_env)() as database, database.begin():
        with pytest.raises(ValueError, match="invited tester"):
            await script.reset_tester(database, "synthetic@example.com")
        with pytest.raises(ValueError, match="No such tester"):
            await script.reset_tester(database, "tester-99@example.org")


async def test_account_steps_refuse_any_database_but_the_live_test_one(auth_env, tmp_path):
    script = tool()
    env = tmp_path / "live-test.env"
    owner = auth_env.database_url.get_secret_value()
    env.write_text(f"DWELLGROUND_MIGRATION_DATABASE_URL={owner}\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="dwellground_live_test"):
        await script.with_database(lambda database: script.create_testers(database, 1), env)
    with pytest.raises(RuntimeError, match="setup first"):
        await script.with_database(lambda database: None, tmp_path / "missing.env")


def test_tester_count_is_bounded():
    with pytest.raises(ValueError, match="between 1 and 50"):
        tool().main(["testers", "0"])


def test_signup_opens_only_when_the_settings_would_start(tmp_path, monkeypatch, capsys):
    # Decision 197: an existing choice is kept on rerun; opening is refused without real email.
    script = tool()
    env = tmp_path / "live-test.env"
    env.write_text("DWELLGROUND_SELF_REGISTRATION=false" + chr(10), encoding="utf-8")
    monkeypatch.setattr(script, "problems", lambda path: [])
    assert script.signup("open", env) == 0
    assert script.env_values(env.read_text())["DWELLGROUND_SELF_REGISTRATION"] == "true"
    kept = script.env_values(script.env_update(env.read_text(), APP, OWNER))
    assert kept["DWELLGROUND_SELF_REGISTRATION"] == "true"
    monkeypatch.setattr(script, "problems", lambda path: ["open sign-up needs real email"])
    assert script.signup("closed", env) == 1
    assert script.env_values(env.read_text())["DWELLGROUND_SELF_REGISTRATION"] == "true"
    assert "not changed" in capsys.readouterr().out


def stand_in_clamav(passes_clean=True, catches_virus=True):
    def scan(settings, content):
        assert settings.media_scanner == "clamav" and settings.media_clamav_port == 3310
        if content == tool().TEST_VIRUS:
            if catches_virus:
                raise tool().MediaFailure("scan_rejected", rejected=True)
            return "ClamAV 1.0.0/1/Mon Nov 24 2026"
        if not passes_clean:
            raise tool().MediaFailure("scanner_unavailable")
        return "ClamAV 1.0.0/1/Mon Nov 24 2026"

    return scan


def test_photo_checking_turns_on_only_when_clamav_proves_itself(tmp_path, monkeypatch, capsys):
    # Decision 202: on only after an ordinary file passes and the test virus is refused.
    script = tool()
    env = tmp_path / "live-test.env"
    env.write_text("DWELLGROUND_MEDIA_SCANNER=unconfigured" + chr(10), encoding="utf-8")
    monkeypatch.setattr(script, "problems", lambda path: [])
    scanner = "DWELLGROUND_MEDIA_SCANNER"
    for broken in (stand_in_clamav(passes_clean=False), stand_in_clamav(catches_virus=False)):
        assert script.scanner("on", env, broken) == 1
        assert script.env_values(env.read_text())[scanner] == "unconfigured"
    assert "not turned on" in capsys.readouterr().out
    assert script.scanner("on", env, stand_in_clamav()) == 0
    assert script.env_values(env.read_text())[scanner] == "clamav"
    kept = script.env_values(script.env_update(env.read_text(), APP, OWNER))
    assert kept[scanner] == "clamav"
    assert script.scanner("off", env, stand_in_clamav(passes_clean=False)) == 0
    assert script.env_values(env.read_text())[scanner] == "unconfigured"


def test_new_settings_start_with_photo_checking_off():
    script = tool()
    values = script.env_values(script.env_update("", APP, OWNER))
    assert values["DWELLGROUND_MEDIA_SCANNER"] == "unconfigured"


async def test_open_areas_records_dawaki_and_gwarinpa_once_per_run(auth_env):
    # Decision 205: the founder's privileged administrator opens the two pilot areas.
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models.geography import GeographyNode
    from app.services import pilot
    from tests.auth.test_lifecycle import administrator

    script = tool()
    async with auth_env.client() as staff, auth_env.client() as other:
        founder = "founder-admin@example.com"
        await administrator(auth_env, staff, founder, "privileged_administrator")
        await administrator(auth_env, other, "plain-admin@example.com")
    for email in ("plain-admin@example.com", "nobody@example.com"):
        async with AsyncSession(auth_env.engine) as database, database.begin():
            with pytest.raises(ValueError, match="privileged administrator"):
                await script.open_areas(database, email)
    for expected in (1, 2):
        async with AsyncSession(auth_env.engine) as database, database.begin():
            assert await script.open_areas(database, "Founder-Admin@example.com") == expected
    async with AsyncSession(auth_env.engine) as database:
        labels = sorted((await database.scalars(select(GeographyNode.label))).all())
        decision = pilot.values(await pilot.current(database))
    assert labels == ["Dawaki", "Federal Capital Territory", "Gwarinpa", "Nigeria"]
    assert len(decision.neighborhood_ids) == 2 and decision.include_localities
    assert set(decision.property_types) == {"self_contained", "flat", "house"}
    assert pilot.effective(decision, datetime.now(UTC)) == "approved"


def test_real_texts_turn_on_only_with_a_key_file_and_sender(tmp_path, monkeypatch, capsys):
    # Decision 213: the key comes from the founder's private file and is never printed.
    script = tool()
    env = tmp_path / "live-test.env"
    env.write_text("DWELLGROUND_SELF_REGISTRATION=false" + chr(10), encoding="utf-8")
    key_file = tmp_path / "termii-api-key"
    monkeypatch.setattr(script, "problems", lambda path: [])
    assert script.sms("on", "DWELLGRND", env, key_file) == 1  # no key yet
    key_file.write_text("tlv_synthetic_key_0123456789abcdef" * 2, encoding="utf-8")
    assert script.sms("on", "DWELLGRND", env, key_file) == 1  # pasted twice
    assert "DWELLGROUND_TERMII_API_KEY" not in script.env_values(env.read_text())
    key_file.write_text("tlv_synthetic_key_0123456789abcdef" + chr(10), encoding="utf-8")
    assert script.sms("on", None, env, key_file) == 1  # no sender
    assert script.sms("on", "DWELLGRND", env, key_file) == 0
    values = script.env_values(env.read_text())
    assert values["DWELLGROUND_TERMII_API_KEY"] == "tlv_synthetic_key_0123456789abcdef"
    assert values["DWELLGROUND_TERMII_SENDER"] == "DWELLGRND"
    assert "tlv_synthetic" not in capsys.readouterr().out
    assert script.sms("off", None, env, key_file) == 0
    values = script.env_values(env.read_text())
    assert "DWELLGROUND_TERMII_API_KEY" not in values and "DWELLGROUND_TERMII_SENDER" not in values


def test_google_sign_in_turns_on_only_with_a_secret_file_and_client_id(
    tmp_path, monkeypatch, capsys
):
    # Decision 227: the secret comes from the founder's private file and is never printed.
    script = tool()
    env = tmp_path / "live-test.env"
    env.write_text("DWELLGROUND_SELF_REGISTRATION=false" + chr(10), encoding="utf-8")
    secret_file = tmp_path / "google-client-secret"
    client = "123456789012-abcdefghij0123456789klmnopqrstuv.apps.googleusercontent.com"
    monkeypatch.setattr(script, "problems", lambda path: [])
    assert script.google("on", client, env, secret_file) == 1  # no secret yet
    secret_file.write_text("GOCSPX-synthetic_secret_0123456789" + chr(10), encoding="utf-8")
    assert script.google("on", None, env, secret_file) == 1  # no client ID
    assert script.google("on", "not-a-client-id", env, secret_file) == 1
    assert script.google("on", client, env, secret_file) == 0
    values = script.env_values(env.read_text())
    assert values["DWELLGROUND_GOOGLE_CLIENT_ID"] == client
    assert values["DWELLGROUND_GOOGLE_CLIENT_SECRET"] == "GOCSPX-synthetic_secret_0123456789"
    assert "GOCSPX" not in capsys.readouterr().out
    assert script.google("off", None, env, secret_file) == 0
    values = script.env_values(env.read_text())
    assert "DWELLGROUND_GOOGLE_CLIENT_ID" not in values
    assert "DWELLGROUND_GOOGLE_CLIENT_SECRET" not in values
