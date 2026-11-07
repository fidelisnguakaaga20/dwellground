"""F30: change the staff authenticator encryption key without re-enrolment (decision 162)."""

import importlib.util
import time
from pathlib import Path

import pyotp
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select

from app.models.auth import StaffMfa
from app.services.mfa_rotation import key_status, reencrypt
from tests.auth.support import post
from tests.auth.test_mfa import finish, provision, setup, staff_login
from tests.auth.test_retention import factory

pytestmark = pytest.mark.integration
SCRIPT = Path(__file__).resolve().parents[3] / "scripts/rotate_mfa_key.py"


def rotation_script():
    spec = importlib.util.spec_from_file_location("rotate_mfa_key_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def new_key():
    return SecretStr(Fernet.generate_key().decode("ascii"))


async def enrolled(auth_env):
    payload = await provision(auth_env)
    async with auth_env.client() as client:
        value = await setup(client, payload)
        assert (await finish(client, value)).status_code == 200
        assert (await post(client, "logout", {})).status_code == 200
    return payload, value["secret"]


async def stored(auth_env):
    async with auth_env.engine.connect() as connection:
        return (await connection.execute(select(StaffMfa.secret_ciphertext))).scalars().all()


async def run(auth_env, step, settings):
    async with factory(auth_env)() as database, database.begin():
        return await step(database, settings)


async def sign_in(auth_env, payload, secret, window, monkeypatch, **keys):
    moment = (int(time.time() // 30) + window) * 30
    monkeypatch.setattr("app.core.mfa_security.time.time", lambda: moment)
    async with auth_env.client(**keys) as client:
        response = await staff_login(client, payload, pyotp.TOTP(secret).at(moment))
        return response.status_code


async def test_key_change_keeps_every_authenticator_working(auth_env, monkeypatch):
    payload, secret = await enrolled(auth_env)
    old, new = auth_env.mfa_encryption_key, new_key()
    changing = {"mfa_encryption_key": new, "mfa_previous_encryption_key": old}

    # During the change the old secret still reads, so staff keep signing in.
    assert await sign_in(auth_env, payload, secret, 2, monkeypatch, **changing) == 200
    assert await run(auth_env, key_status, auth_env.settings(**changing)) == {
        "secrets": 1,
        "current_key": 0,
        "previous_key_only": 1,
        "unreadable": 0,
    }
    before = await stored(auth_env)
    assert await run(auth_env, reencrypt, auth_env.settings(**changing)) == {
        "secrets": 1,
        "rewritten": 1,
    }
    assert await stored(auth_env) != before
    status = await run(auth_env, key_status, auth_env.settings(**changing))
    assert status["current_key"] == 1 and status["previous_key_only"] == 0
    # Running it again rewrites nothing.
    assert (await run(auth_env, reencrypt, auth_env.settings(**changing)))["rewritten"] == 0

    # After the change only the new key is needed, and the old key alone no longer reads.
    assert await sign_in(auth_env, payload, secret, 4, monkeypatch, mfa_encryption_key=new) == 200
    assert await sign_in(auth_env, payload, secret, 6, monkeypatch, mfa_encryption_key=old) == 503


async def test_unreadable_secret_refuses_and_changes_nothing(auth_env):
    await enrolled(auth_env)
    before = await stored(auth_env)
    strangers = auth_env.settings(
        mfa_encryption_key=new_key(), mfa_previous_encryption_key=new_key()
    )
    assert (await run(auth_env, key_status, strangers))["unreadable"] == 1
    with pytest.raises(RuntimeError, match="unreadable"):
        await run(auth_env, reencrypt, strangers)
    assert await stored(auth_env) == before


def test_settings_reject_an_unsafe_previous_key(auth_env):
    current = new_key()
    with pytest.raises(ValueError, match="must differ"):
        auth_env.settings(mfa_encryption_key=current, mfa_previous_encryption_key=current)
    with pytest.raises(ValueError, match="needs a current"):
        auth_env.settings(mfa_encryption_key=None, mfa_previous_encryption_key=current)
    with pytest.raises(ValueError, match="Fernet"):
        auth_env.settings(mfa_previous_encryption_key=SecretStr("not-a-key"))


def test_begin_and_finish_edit_only_the_key_lines(tmp_path):
    script = rotation_script()
    env = tmp_path / ".env"
    old = Fernet.generate_key().decode("ascii")
    env.write_text(f"# local\nDWELLGROUND_OTHER=keep\n{script.CURRENT}={old}\n", encoding="utf-8")
    script.begin(env)
    values = script.env_values(env.read_text(encoding="utf-8"))
    assert values[script.PREVIOUS] == old and values[script.CURRENT] != old
    Fernet(values[script.CURRENT].encode("ascii"))
    assert values["DWELLGROUND_OTHER"] == "keep" and "# local" in env.read_text(encoding="utf-8")
    with pytest.raises(RuntimeError, match="already in progress"):
        script.begin(env)
    pending = {"secrets": 1, "current_key": 0, "previous_key_only": 1, "unreadable": 0}
    with pytest.raises(RuntimeError, match="reencrypt first"):
        script.finish(pending, env)
    assert script.PREVIOUS in script.env_values(env.read_text(encoding="utf-8"))
    script.finish({**pending, "current_key": 1, "previous_key_only": 0}, env)
    after = script.env_values(env.read_text(encoding="utf-8"))
    assert script.PREVIOUS not in after and after[script.CURRENT] == values[script.CURRENT]
    with pytest.raises(RuntimeError, match="No key change"):
        script.finish({**pending, "current_key": 1, "previous_key_only": 0}, env)


def test_begin_refuses_without_a_current_key(tmp_path):
    script = rotation_script()
    env = tmp_path / ".env"
    env.write_text("DWELLGROUND_OTHER=keep\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="No current MFA key"):
        script.begin(env)
    assert env.read_text(encoding="utf-8") == "DWELLGROUND_OTHER=keep\n"


async def test_command_steps_run_only_on_guarded_databases(auth_env):
    script = rotation_script()
    await enrolled(auth_env)
    synthetic = auth_env.settings()
    counts = await script.database_step(synthetic, key_status, test_database=True)
    assert counts["current_key"] == 1
    with pytest.raises(RuntimeError, match="Refusing"):
        development = synthetic.model_copy(update={"environment": "development"})
        await script.database_step(development, key_status)
