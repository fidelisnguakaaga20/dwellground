import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.permissions import permissions_for
from app.schemas.auth import LoginInput
from app.services.local_staff import assert_owned_staff_database


@pytest.mark.parametrize("key", ["secretmarker", "!" * 44, "秘密"])
def test_mfa_encryption_configuration_hides_invalid_secrets(key):
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, mfa_encryption_key=key)
    assert key not in str(error.value)


@pytest.mark.parametrize("code", ["12345", "１２３４５６", "x" * 32, "1234567"])
def test_mfa_login_inputs_reject_malformed_codes_without_echoing(code):
    with pytest.raises(ValidationError) as error:
        LoginInput(email="staff@example.com", password="Synthetic password", mfa_code=code)
    assert code not in str(error.value)


def test_founder_access_is_explicit_and_admin_does_not_inherit_it():
    assert "founder:private" not in permissions_for(["administrator", "privileged_administrator"])
    assert "founder:private" in permissions_for(["founder_private"])
    assert permissions_for(["unknown"]) == set()


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://synthetic:unused@127.0.0.1:5432/dwellground_dev",
        "postgresql+asyncpg://synthetic:unused@127.0.0.1:15432/other_app",
        "postgresql+asyncpg://synthetic:unused@foreign.invalid:15432/dwellground_dev",
        "postgresql+asyncpg://synthetic:unused@127.0.0.1:55432/dwellground_dev",
    ],
)
async def test_staff_provisioning_refuses_other_database_targets_before_connecting(url):
    settings = Settings(_env_file=None, database_url=url)
    with pytest.raises(RuntimeError, match="Refusing"):
        await assert_owned_staff_database(settings, None)
