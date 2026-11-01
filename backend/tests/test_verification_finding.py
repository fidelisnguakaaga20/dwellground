import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.permissions import permissions_for
from app.schemas.verification_finding import FindingSave


def test_finding_mode_and_permission_are_separate_and_fail_closed():
    assert not Settings(_env_file=None).field_findings_synthetic
    with pytest.raises(ValidationError):
        Settings(_env_file=None, field_findings_synthetic=True)
    assert "verification_findings:write" in permissions_for(["property_verifier"])
    for roles in (
        ["administrator"],
        ["privileged_administrator"],
        ["landlord"],
        ["field_reporter"],
        ["founder_private"],
        ["property_verifier", "administrator"],
    ):
        assert "verification_findings:write" not in permissions_for(roles)


@pytest.mark.parametrize(
    "extra",
    [
        {"outcome": "supports_review"},
        {"resource_id": "not-an-id"},
        {"attested": "true"},
        {"free_text": "Do not accept free text"},
        {"outcome": "inconsistent", "reason": "evidence_conflict", "attested": True},
    ],
)
def test_finding_contract_rejects_unbound_sources_and_unstructured_data(extra):
    with pytest.raises(ValidationError):
        FindingSave(
            expected_version=0,
            expected_assignment_version=2,
            expected_review_version=1,
            expected_context="0" * 64,
            **{"outcome": "not_established", "reason": "evidence_missing", **extra},
        )
