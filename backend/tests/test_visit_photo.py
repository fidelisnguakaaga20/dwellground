import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.permissions import permissions_for
from app.schemas.visit_photo import ConsentDecision


def test_visit_photo_mode_defaults_off_and_requires_independent_guarded_intake():
    assert not Settings(_env_file=None).visit_photos_synthetic
    with pytest.raises(ValidationError):
        Settings(_env_file=None, visit_photos_synthetic=True)
    assert "visit_photos:submit" in permissions_for(["property_verifier"])
    for roles in (
        ["landlord"],
        ["administrator"],
        ["privileged_administrator"],
        ["property_verifier", "tenant"],
    ):
        assert "visit_photos:submit" not in permissions_for(roles)


@pytest.mark.parametrize(
    "extra",
    [
        {"acknowledgement": "yes"},
        {"expected_version": True},
        {"expected_version": 257},
        {"contact": "private"},
        {"action": "approved"},
    ],
)
def test_consent_contract_rejects_coercion_unbounded_versions_and_private_text(extra):
    with pytest.raises(ValidationError):
        ConsentDecision.model_validate(
            {
                "expected_version": 0,
                "expected_visit_version": 2,
                "expected_policy_version": 1,
                "action": "permitted",
                **extra,
            }
        )
