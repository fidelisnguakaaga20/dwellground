import hashlib
import io

import pytest
from PIL import Image
from pydantic import ValidationError

from app.core.config import Settings
from app.services.evidence_access import read_image


@pytest.mark.parametrize("field", ["sha", "size", "width", "height", "bytes"])
def test_private_read_rejects_changed_file_or_metadata(field, tmp_path):
    output = io.BytesIO()
    Image.new("RGB", (16, 12), "green").save(output, "WEBP")
    data = output.getvalue()
    path = tmp_path / "synthetic.webp"
    path.write_bytes(data)
    item = {
        "path": path,
        "size": len(data),
        "sha": hashlib.sha256(data).hexdigest(),
        "width": 16,
        "height": 12,
    }
    assert read_image(item) == data
    if field == "bytes":
        path.write_bytes(b"changed")
    elif field == "sha":
        item[field] = "f" * 64
    else:
        item[field] += 1
    with pytest.raises((OSError, ValueError)):
        read_image(item)


def test_synthetic_access_cannot_be_enabled_without_guarded_intake():
    with pytest.raises(ValidationError, match="guarded synthetic intake"):
        Settings(_env_file=None, evidence_synthetic_access=True)


def test_access_audit_findings_block_snapshot_completion(tmp_path):
    from tests.test_media_recovery import recovery_script

    script = recovery_script()
    counts = dict.fromkeys(script.INVARIANT_NAMES, 0)
    counts["evidence_access_history_mismatch"] = 1
    with pytest.raises(RuntimeError, match="Audit findings"):
        script.complete_clean_snapshot(tmp_path, counts)
    assert not (tmp_path / "snapshot.json").exists()
