import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_missing_database_is_explicit_and_not_sqlite() -> None:
    settings = Settings(_env_file=None, database_url=None, test_database_url=None)
    assert settings.database_url is None


def test_database_credentials_are_redacted_from_settings() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://user:synthetic-secret@127.0.0.1/example",
    )
    assert "synthetic-secret" not in repr(settings)


@pytest.mark.parametrize(
    "url",
    ["sqlite:///local.db", "postgresql://user:synthetic-secret@127.0.0.1/db", "invalid"],
)
def test_wrong_database_driver_is_rejected_without_exposing_input(url: str) -> None:
    with pytest.raises(ValidationError) as failure:
        Settings(_env_file=None, database_url=url)
    assert "synthetic-secret" not in str(failure.value)
    assert "postgresql+asyncpg" in str(failure.value)


@pytest.mark.parametrize("timeout", [0, -1, 31])
def test_probe_timeout_is_bounded(timeout: float) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_timeout_seconds=timeout)
