import uuid

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from pypdf.errors import PdfReadError

from app.core.config import Settings
from app.jobs.document_inspect import inspect
from app.services import evidence
from app.services.media_recovery import MediaManifest
from tests.evidence_fixtures import pdf
from tests.photo_fixtures import picture


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not a document",
        b"%PDF-1.7\nprivate truncated content",
        pdf(0),
        pdf(21),
        pdf(encrypted=True),
    ],
)
def test_format_admission_refuses_invalid_empty_encrypted_and_excessive_documents(content):
    with pytest.raises((ValueError, HTTPException, PdfReadError)):
        inspect(content)


async def test_real_child_validates_pdf_and_image_without_copying_contents():
    for content, expected in ((pdf(), "PDF"), (picture(), "PNG")):
        result = await evidence.inspect_document(content)
        assert result["document_format"] == expected
        assert result["byte_size"] == len(content) and len(result["content_digest"]) == 64
        assert set(result) == {
            "document_format",
            "width",
            "height",
            "pages",
            "byte_size",
            "content_digest",
        }
    with pytest.raises(HTTPException) as failed:
        await evidence.inspect_document(b"%PDF-1.7\nPRIVATE_PARSE_ERROR")
    assert failed.value.status_code == 422 and "PRIVATE_PARSE_ERROR" not in str(failed.value)


def test_synthetic_switch_cannot_be_enabled_in_development_or_without_guarded_database():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, evidence_synthetic_intake=True)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="test", evidence_synthetic_intake=True)


def test_old_media_manifest_cannot_smuggle_evidence_members():
    name = f"evidence/{uuid.uuid4().hex}.quarantine"
    entry = {"size": 1, "sha256": "a" * 64, "referenced": True}
    with pytest.raises(ValidationError):
        MediaManifest(version=1, files={name: entry})
    assert MediaManifest(version=2, files={name: entry}).version == 2


def test_storage_counts_crash_orphans_and_preserves_them(tmp_path, monkeypatch):
    monkeypatch.setattr(evidence, "quarantine_directory", lambda _: tmp_path)
    monkeypatch.setattr(
        "app.services.evidence_storage.derivative_directory", lambda _: tmp_path / "derivatives"
    )
    orphan = tmp_path / f"{uuid.uuid4().hex}.quarantine"
    orphan.write_bytes(b"retained orphan")
    monkeypatch.setattr(evidence, "MAX_STORAGE_BYTES", orphan.stat().st_size)
    with pytest.raises(HTTPException):
        evidence.store_original(None, uuid.uuid4(), b"more bytes")
    assert orphan.read_bytes() == b"retained orphan"
    assert list(tmp_path.iterdir()) == [orphan]
