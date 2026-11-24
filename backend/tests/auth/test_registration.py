import asyncio

import pytest
from sqlalchemy import func, select

from app.core.auth_security import password_matches
from app.models.auth import AuthAuditLog, User, UserRole
from tests.auth.support import PASSWORD, csrf, login, post, register

pytestmark = pytest.mark.integration


async def test_registration_normalizes_email_hashes_password_and_grants_only_tenant(auth_env):
    async with auth_env.client() as client:
        payload = await register(client, email="  Synthetic@EXAMPLE.COM  ")
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        result = await login(client, payload)
        assert result.status_code == 200
        profile = result.json()
        assert profile["email"] == "synthetic@example.com"
        assert profile["roles"] == ["tenant"]
        assert profile["email_verified"] is False and profile["phone_verified"] is False
        assert set(profile) == {
            "id",
            "full_name",
            "email",
            "roles",
            "email_verified",
            "phone_verified",
        }
        assert PASSWORD not in result.text and "password_hash" not in result.text
    async with auth_env.engine.connect() as connection:
        row = (await connection.execute(select(User.__table__))).one()
        assert row.password_hash.startswith("$argon2id$")
        assert password_matches(row.password_hash, PASSWORD)
        assert row.email_verified_at is None and row.phone_verified_at is None
        roles = (await connection.execute(select(UserRole.role))).scalars().all()
        assert roles == ["tenant"]


async def test_duplicate_email_has_generic_response_and_preserves_credentials(auth_env):
    async with auth_env.client() as client:
        payload = {
            "full_name": "First Synthetic",
            "email": "duplicate@example.com",
            "password": PASSWORD,
        }
        first = await post(client, "register", payload)
        second = await post(
            client,
            "register",
            {
                **payload,
                "full_name": "Other Synthetic",
                "email": "DUPLICATE@example.com",
                "password": "Different synthetic password 2026!",
            },
        )
        assert first.status_code == second.status_code == 202
        assert first.json() == second.json()
        assert (await login(client, payload)).status_code == 200
    async with auth_env.engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(User)) == 1
        assert (
            await connection.scalar(
                select(func.count())
                .select_from(AuthAuditLog)
                .where(AuthAuditLog.action == "registered")
            )
            == 1
        )


async def test_concurrent_case_variant_registrations_create_one_account(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        first_token, second_token = await asyncio.gather(csrf(first), csrf(second))
        payload = {
            "full_name": "Concurrent Synthetic",
            "email": "race@example.com",
            "password": PASSWORD,
        }
        results = await asyncio.gather(
            first.post(
                "/api/v1/auth/register", json=payload, headers={"X-CSRF-Token": first_token}
            ),
            second.post(
                "/api/v1/auth/register",
                json={**payload, "email": "RACE@example.com"},
                headers={"X-CSRF-Token": second_token},
            ),
        )
        assert [result.status_code for result in results] == [202, 202]
    async with auth_env.engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(User)) == 1
        assert await connection.scalar(select(func.count()).select_from(UserRole)) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("role", "administrator"),
        ("roles", ["founder_private"]),
        ("status", "active"),
        ("email_verified", True),
        ("phone_verified_at", "2026-10-25"),
        ("id", "chosen-id"),
    ],
)
async def test_registration_rejects_privilege_or_verification_injection(auth_env, field, value):
    async with auth_env.client() as client:
        result = await post(
            client,
            "register",
            {
                "full_name": "Synthetic Resident",
                "email": "safe@example.com",
                "password": PASSWORD,
                field: value,
            },
        )
        assert result.status_code == 422
        assert PASSWORD not in result.text
    async with auth_env.engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(User)) == 0


@pytest.mark.parametrize(
    "password", ["short", "Kq7#vM2", "x" * 129, "passwordpassword", "Password1", "12345678"]
)
async def test_registration_rejects_invalid_password_without_echoing_it(auth_env, password):
    async with auth_env.client() as client:
        result = await post(
            client,
            "register",
            {
                "full_name": "Synthetic Resident",
                "email": "weak@example.com",
                "password": password,
            },
        )
        assert result.status_code == 422
        assert password not in result.text
        assert "input" not in result.text


@pytest.mark.parametrize("password", [" " + PASSWORD + " ", "Xy!" * 42 + "AB"])
async def test_passwords_are_not_trimmed_or_truncated(auth_env, password):
    async with auth_env.client() as client:
        payload = await register(client, password=password)
        result = await login(client, payload)
        assert result.status_code == 200


async def test_invalid_email_and_sql_like_input_do_not_change_schema(auth_env):
    async with auth_env.client() as client:
        result = await post(
            client,
            "register",
            {
                "full_name": "Synthetic Resident",
                "email": "' OR 1=1; --",
                "password": PASSWORD,
            },
        )
        assert result.status_code == 422
    async with auth_env.engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(User)) == 0


async def test_an_uncommon_eight_character_password_is_enough(auth_env):
    # Decision 198: ordinary accounts need 8 characters that are not a common password.
    async with auth_env.client() as client:
        await register(client, "eight@example.com", password="Kq7#vM2p")
    async with auth_env.engine.connect() as connection:
        row = (
            await connection.execute(select(User).where(User.email == "eight@example.com"))
        ).one()
    assert password_matches(row.password_hash, "Kq7#vM2p")
