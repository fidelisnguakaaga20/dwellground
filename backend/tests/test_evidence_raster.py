import asyncio
import io
import json
import struct
import zipfile

import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

from app.integrations.media_scanner import MediaFailure
from app.jobs.document_transform import transform
from app.services.evidence_raster import parse_bundle
from app.services.evidence_render import convert_bytes
from tests.evidence_fixtures import pdf
from tests.photo_fixtures import picture


@pytest.mark.parametrize("format_name", ["PNG", "JPEG", "WEBP"])
async def test_real_image_conversion_is_bounded_oriented_and_metadata_free(format_name):
    output = io.BytesIO()
    exif = Image.Exif()
    exif[270] = "SYNTHETIC_PRIVATE_LOCATION"
    exif[274] = 6
    with Image.new("RGB", (2000, 1000), "blue") as image:
        image.save(output, format=format_name, exif=exif)
    renderer, pages = await convert_bytes(output.getvalue(), format_name, 1)
    assert renderer == "Pillow/13.0.0" and len(pages) == 1
    assert (pages[0].metadata.width, pages[0].metadata.height) == (800, 1600)
    assert b"SYNTHETIC_PRIVATE_LOCATION" not in pages[0].content
    with Image.open(io.BytesIO(pages[0].content)) as prepared:
        prepared.load()
        assert prepared.format == "WEBP" and prepared.mode == "RGB"
        assert not prepared.getexif() and not prepared.is_animated
        assert not any(key in prepared.info for key in ("exif", "xmp", "icc_profile"))


@pytest.mark.parametrize("count", [1, 2, 20])
async def test_real_pdf_rasterization_has_exact_pages_and_aggregate_bounds(count):
    renderer, pages = await convert_bytes(pdf(pages=count), "PDF", count)
    assert renderer == "pypdfium2/5.14.0" and len(pages) == count
    assert sum(p.metadata.width * p.metadata.height for p in pages) <= 24_000_000
    assert sum(p.metadata.byte_size for p in pages) <= 8 * 1024 * 1024
    for page in pages:
        with Image.open(io.BytesIO(page.content)) as image:
            image.load()
            assert image.format == "WEBP" and max(image.size) <= 1600
            assert not image.getexif()


def special_pdf(change):
    writer = PdfWriter()
    page = writer.add_blank_page(width=30000 if change == "giant" else 612, height=792)
    if change == "active":
        writer._root_object[NameObject("/OpenAction")] = DictionaryObject(
            {
                NameObject("/S"): NameObject("/JavaScript"),
                NameObject("/JS"): TextStringObject("SYNTHETIC_NOT_EXECUTED"),
            }
        )
    elif change == "form":
        writer._root_object[NameObject("/AcroForm")] = DictionaryObject()
    elif change in {"associated-document", "associated-page"}:
        target = writer._root_object if change == "associated-document" else page
        target[NameObject("/AF")] = ArrayObject([DictionaryObject()])
    elif change == "annotation":
        page[NameObject("/Annots")] = ArrayObject(
            [DictionaryObject({NameObject("/Subtype"): NameObject("/Text")})]
        )
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


@pytest.mark.parametrize(
    "change",
    [
        "giant",
        "active",
        "form",
        "annotation",
        "associated-document",
        "associated-page",
        "encrypted",
        "too-many",
        "malformed",
    ],
)
async def test_unsupported_pdf_features_fail_without_returning_partial_pages(change):
    content = (
        pdf(encrypted=True)
        if change == "encrypted"
        else pdf(pages=21)
        if change == "too-many"
        else b"%PDF-1.7 broken"
        if change == "malformed"
        else special_pdf(change)
    )
    with pytest.raises(MediaFailure):
        await convert_bytes(content, "PDF", 1)


async def test_parent_rejects_page_count_or_format_disagreement():
    for format_name, count in (("PDF", 2), ("PNG", 1)):
        with pytest.raises(MediaFailure):
            await convert_bytes(pdf(), format_name, count)


async def test_child_environment_excludes_application_secrets(monkeypatch):
    original = asyncio.create_subprocess_exec
    captured = []
    monkeypatch.setenv("DWELLGROUND_SYNTHETIC_SECRET", "DO_NOT_PASS")

    async def start(*args, **kwargs):
        captured.append(kwargs["env"])
        return await original(*args, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    await convert_bytes(picture(), "PNG", 1)
    assert captured and "DWELLGROUND_SYNTHETIC_SECRET" not in captured[0]
    assert set(captured[0]) <= {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "PYTHONPATH"}


async def test_timeout_kills_the_child_without_creating_files(monkeypatch):
    original = asyncio.timeout
    processes = []
    start = asyncio.create_subprocess_exec

    async def spawn(*args, **kwargs):
        process = await start(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(asyncio, "timeout", lambda _: original(0.001))
    with pytest.raises(TimeoutError):
        await convert_bytes(pdf(pages=20), "PDF", 20)
    assert processes and processes[0].returncode is not None


@pytest.fixture
def raster_bundle():
    return transform(picture())


@pytest.mark.parametrize(
    "change",
    [
        "traversal",
        "duplicate",
        "compression",
        "extra",
        "duplicate-json",
        "digest",
        "dimensions",
        "order",
        "metadata-chunk",
        "too-large",
    ],
)
def test_malformed_or_active_raster_bundles_are_rejected(raster_bundle, change):
    with zipfile.ZipFile(io.BytesIO(raster_bundle)) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(entries["manifest.json"])
    if change == "traversal":
        entries["../escape"] = b"bad"
    if change == "extra":
        manifest["original"] = "PRIVATE_SOURCE"
    if change == "digest":
        manifest["pages"][0]["content_digest"] = "a" * 64
    if change == "dimensions":
        manifest["pages"][0]["width"] += 1
    if change == "order":
        manifest["pages"][0]["ordinal"] = 2
    if change == "metadata-chunk":
        data = bytearray(entries["0001.webp"])
        data.extend(b"EXIF\x04\0\0\0TEST")
        struct.pack_into("<I", data, 4, len(data) - 8)
        entries["0001.webp"] = bytes(data)
        import hashlib

        manifest["pages"][0]["content_digest"] = hashlib.sha256(data).hexdigest()
        manifest["pages"][0]["byte_size"] = len(data)
    entries["manifest.json"] = json.dumps(manifest).encode()
    if change == "duplicate-json":
        entries["manifest.json"] = entries["manifest.json"].replace(
            b'"renderer":', b'"renderer":"Pillow/13.0.0","renderer":', 1
        )
    if change == "too-large":
        entries["0001.webp"] = b"a" * (2 * 1024 * 1024 + 1)
    output = io.BytesIO()
    with zipfile.ZipFile(
        output,
        "w",
        compression=zipfile.ZIP_DEFLATED if change == "compression" else zipfile.ZIP_STORED,
    ) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        if change == "duplicate":
            with pytest.warns(UserWarning):
                archive.writestr("0001.webp", entries["0001.webp"])
    with pytest.raises(ValueError):
        parse_bundle(output.getvalue(), "PNG", 1)
