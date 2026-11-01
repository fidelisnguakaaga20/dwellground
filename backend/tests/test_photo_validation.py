import io
from tempfile import TemporaryDirectory

import pytest
from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

from app.core.config import BACKEND_DIRECTORY, Settings
from app.services.photo import MAX_PHOTO_BYTES, inspect_image, store_original
from tests.photo_fixtures import picture


@pytest.mark.parametrize("image_format", ["JPEG", "PNG", "WEBP"])
def test_detects_actual_image_content_and_dimensions(image_format):
    values = inspect_image(picture(image_format))
    assert values["image_format"] == image_format
    assert (values["width"], values["height"]) == (16, 12)
    assert len(values["content_digest"]) == 64


@pytest.mark.parametrize(
    "content",
    [b"", b"<svg>untrusted</svg>", b"%PDF-fake", b"\x89PNG\r\n\x1a\ntruncated", b"MZexecutable"],
)
def test_invalid_and_spoofed_files_are_rejected(content):
    with pytest.raises(HTTPException) as error:
        inspect_image(content)
    assert error.value.status_code in {413, 422}


def test_oversize_is_rejected_before_decoding():
    with pytest.raises(HTTPException) as error:
        inspect_image(b"x" * (MAX_PHOTO_BYTES + 1))
    assert error.value.status_code == 413


def test_truncated_valid_image_is_rejected():
    with pytest.raises(HTTPException) as error:
        inspect_image(picture("JPEG")[:-20])
    assert error.value.status_code == 422


def test_excessive_dimensions_and_pixel_count_are_rejected():
    for size in ((12001, 1), (6000, 4001)):
        with pytest.raises(HTTPException) as error:
            inspect_image(picture(size=size))
        assert error.value.status_code == 422


def test_animated_png_is_rejected():
    output = io.BytesIO()
    with Image.new("RGB", (4, 4), "red") as first, Image.new("RGB", (4, 4), "blue") as second:
        first.save(output, format="PNG", save_all=True, append_images=[second])
    with pytest.raises(HTTPException) as error:
        inspect_image(output.getvalue())
    assert error.value.status_code == 422


def test_storage_is_workspace_bound_and_exclusive_and_keeps_only_uuid_names():
    import uuid

    root = BACKEND_DIRECTORY.parent
    with pytest.raises(ValidationError):
        Settings(_env_file=None, local_photo_quarantine="frontend/public/photos")
    with TemporaryDirectory(dir=root / ".cache", prefix="photo-storage-") as directory:
        settings = Settings(_env_file=None, local_photo_quarantine=directory)
        photo_id = uuid.uuid4()
        path = store_original(settings, photo_id, picture())
        assert path.name == f"{photo_id.hex}.quarantine"
        assert path.read_bytes() == picture()
        with pytest.raises(FileExistsError):
            store_original(settings, photo_id, b"replacement")
        assert path.read_bytes() == picture()
