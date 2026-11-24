"""Decision 198: 8 characters for ordinary accounts, 15 for staff, common passwords refused."""

import pytest
from pydantic import SecretStr

from app.core.common_passwords import common_password
from app.schemas.auth import RegistrationInput


def test_the_common_list_is_loaded_and_ignores_case_and_spaces():
    assert common_password("password1") and common_password(" PASSWORD1 ")
    assert common_password("12345678") and common_password("passwordpassword")
    assert not common_password("Kq7#vM2p")


@pytest.mark.parametrize("password", ["Kq7#vM2p", "a quiet green hill"])
def test_ordinary_accounts_accept_uncommon_eight_character_passwords(password):
    assert RegistrationInput.registration_password(SecretStr(password))


@pytest.mark.parametrize(
    "password, problem", [("Kq7#vM2", "at least 8"), ("iloveyou", "too common")]
)
def test_ordinary_accounts_refuse_short_or_common_passwords(password, problem):
    with pytest.raises(ValueError, match=problem):
        RegistrationInput.registration_password(SecretStr(password))


def test_staff_keep_fifteen_characters():
    with pytest.raises(ValueError, match="at least 15"):
        RegistrationInput.staff_password(SecretStr("Kq7#vM2p-14char"[:14]))
    with pytest.raises(ValueError, match="too common"):
        RegistrationInput.staff_password(SecretStr("passwordpassword"))
    assert RegistrationInput.staff_password(SecretStr("Kq7#vM2p and more"))
