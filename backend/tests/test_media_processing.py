import io
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from pydantic import ValidationError

from app.core.config import BACKEND_DIRECTORY, Settings
from app.integrations.media_scanner import MediaFailure, scan_bytes
from app.jobs.image_transform import transform
from app.services.media import convert_bytes
from tests.media_scanner_fixture import synthetic_scanner
from tests.photo_fixtures import picture


def test_unconfigured_scanner_cannot_connect_or_allow_a_photo(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Unconfigured scanner connected")

    monkeypatch.setattr("app.integrations.media_scanner.socket.create_connection", forbidden)
    with pytest.raises(MediaFailure) as error:
        scan_bytes(Settings(_env_file=None), picture())
    assert error.value.code == "scanner_unconfigured" and error.value.blocked


def test_instream_sends_exact_content_and_validates_reply():
    content = picture()
    with synthetic_scanner() as (port, scanned):
        version = scan_bytes(
            Settings(_env_file=None, media_scanner="clamav", media_clamav_port=port), content
        )
    assert "synthetic-test" in version and scanned == [content]


@pytest.mark.parametrize(
    "reply, code",
    [
        (b"stream: Test-Signature FOUND\0", "scan_rejected"),
        (b"stream: ERROR\0", "scanner_protocol"),
        (b"stream: OK extra\0", "scanner_protocol"),
        (b"stream: OK", "scanner_protocol"),
        (b"x" * 513, "scanner_protocol"),
    ],
)
def test_rejected_errors_truncated_and_malformed_replies_never_pass(reply, code):
    with synthetic_scanner(reply=lambda content: reply) as (port, _):
        with pytest.raises(MediaFailure) as error:
            scan_bytes(
                Settings(_env_file=None, media_scanner="clamav", media_clamav_port=port), picture()
            )
    assert error.value.code == code


def test_invalid_scanner_version_is_rejected_before_uploading_bytes():
    with synthetic_scanner(version=b"untrusted-version\0") as (port, scanned):
        with pytest.raises(MediaFailure):
            scan_bytes(
                Settings(_env_file=None, media_scanner="clamav", media_clamav_port=port), picture()
            )
    assert scanned == []


def test_scanner_timeout_never_produces_a_successful_result(monkeypatch):
    def timed_out(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr("app.integrations.media_scanner.socket.create_connection", timed_out)
    with pytest.raises(MediaFailure) as error:
        scan_bytes(Settings(_env_file=None, media_scanner="clamav"), picture())
    assert error.value.code == "scanner_unavailable"


@pytest.mark.parametrize(
    "values",
    [
        {"media_scanner": "fake"},
        {"local_photo_derivatives": "frontend/public"},
        {"local_photo_derivatives": ".local/photo-quarantine"},
        {"media_clamav_port": 80},
    ],
)
def test_unsafe_media_configuration_is_rejected(values):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_derivative_strips_exif_text_location_and_resizes():
    metadata = PngInfo()
    metadata.add_text("Comment", "Synthetic private location")
    exif = Image.Exif()
    exif[270] = "Synthetic EXIF location"
    content = picture(size=(2400, 1800), pnginfo=metadata, exif=exif)
    with TemporaryDirectory(
        dir=BACKEND_DIRECTORY.parent / ".cache", prefix="media-image-"
    ) as folder:
        path = Path(folder) / f"{uuid.uuid4().hex}.webp"
        result = transform(content, path)
        assert result == {"width": 1600, "height": 1200}
        with Image.open(path) as derivative:
            assert derivative.format == "WEBP" and not derivative.getexif()
            assert not any(
                key in derivative.info for key in ("exif", "xmp", "icc_profile", "Comment")
            )
        assert b"Synthetic" not in path.read_bytes()
        with Image.open(io.BytesIO(content)) as original:
            assert original.getexif()[270] == "Synthetic EXIF location"


async def test_real_conversion_child_produces_a_private_bounded_derivative():
    with TemporaryDirectory(
        dir=BACKEND_DIRECTORY.parent / ".cache", prefix="media-child-"
    ) as folder:
        settings = Settings(_env_file=None, local_photo_derivatives=folder)
        output = Path(folder) / f"{uuid.uuid4().hex}.webp"
        result = await convert_bytes(settings, picture(), output)
        assert result["derivative_width"] == 16 and result["derivative_height"] == 12
        assert result["derivative_bytes"] == output.stat().st_size
        assert len(result["derivative_digest"]) == 64


def test_converter_cannot_write_into_public_directory():
    with pytest.raises(ValueError):
        transform(
            picture(), BACKEND_DIRECTORY.parent / "frontend/public" / f"{uuid.uuid4().hex}.webp"
        )
