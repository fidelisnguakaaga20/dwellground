import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.permissions import permissions_for


def test_visit_permission_is_independent_and_sole_role_only():
    assert "field_visits:propose" in permissions_for(["property_verifier"])
    for roles in (
        ["landlord"],
        ["administrator"],
        ["privileged_administrator"],
        ["field_reporter"],
        ["founder_private"],
        ["administrator", "property_verifier"],
    ):
        assert "field_visits:propose" not in permissions_for(roles)


@pytest.mark.parametrize(
    "environment,database",
    [("development", "dwellground_dev"), ("test", "dwellground_dev"), ("test", "other_test")],
)
def test_visit_switch_cannot_enable_real_runtime(environment, database):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            environment=environment,
            field_visits_synthetic=True,
            database_url=f"postgresql+asyncpg://synthetic:fictional@127.0.0.1:15432/{database}",
        )


def test_visit_switch_defaults_off_and_is_separate_from_file_access():
    assert not Settings(_env_file=None).field_visits_synthetic
    value = Settings(
        _env_file=None,
        environment="test",
        field_visits_synthetic=True,
        database_url="postgresql+asyncpg://synthetic:fictional@127.0.0.1:15432/dwellground_auth_test",
    )
    assert not value.evidence_synthetic_access and not value.evidence_synthetic_intake
