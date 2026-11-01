import uuid

import pytest
from pydantic import ValidationError

from app.services.media_recovery import MediaManifest


@pytest.mark.parametrize("version", [1, 2])
def test_old_manifests_cannot_smuggle_private_document_derivatives(version):
    name = f"evidence_derivatives/{uuid.uuid4().hex}.webp"
    with pytest.raises(ValidationError):
        MediaManifest.model_validate(
            {
                "version": version,
                "files": {name: {"size": 1, "sha256": "a" * 64, "referenced": False}},
            }
        )


def test_version_three_keeps_derivative_bytes_bounded_and_empty_orphans_distinct():
    name = f"evidence_derivatives/{uuid.uuid4().hex}.webp"
    row = {"size": 0, "sha256": "a" * 64, "referenced": False}
    assert MediaManifest.model_validate({"version": 3, "files": {name: row}}).files[name].size == 0
    with pytest.raises(ValidationError):
        MediaManifest.model_validate(
            {"version": 3, "files": {name: {**row, "size": 2 * 1024 * 1024 + 1}}}
        )
