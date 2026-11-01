import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"visit_photos_synthetic": True},
        {"evidence_synthetic_access": True},
        {"visit_photos_synthetic": True, "evidence_synthetic_access": True},
        {"environment": "production"},
    ],
)
def test_visit_photo_viewing_requires_all_independent_guarded_modes(overrides):
    assert not Settings(_env_file=None).visit_photo_synthetic_access
    with pytest.raises(ValidationError):
        Settings(_env_file=None, visit_photo_synthetic_access=True, **overrides)


def test_viewing_flag_accepts_only_the_owned_test_database_configuration():
    values = {
        "environment": "test",
        "database_url": "postgresql+asyncpg://synthetic:fixture@127.0.0.1:15432/dwellground_auth_test",
        "evidence_synthetic_intake": True,
        "evidence_synthetic_access": True,
        "field_visits_synthetic": True,
        "visit_photos_synthetic": True,
        "visit_photo_synthetic_access": True,
    }
    assert Settings(_env_file=None, **values).visit_photo_synthetic_access
    for change in (
        {"environment": "development"},
        {"database_url": "postgresql+asyncpg://synthetic:fixture@127.0.0.1:15432/dwellground_dev"},
        {
            "database_url": "postgresql+asyncpg://synthetic:fixture@127.0.0.1:5432/dwellground_auth_test"
        },
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{**values, **change})
