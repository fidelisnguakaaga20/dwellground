"""Bounded, inert raster bundle protocol. No original PDF/image is returned."""

import hashlib
import io
import json
import stat
import struct
import zipfile
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_OUTPUT_BYTES = MAX_TOTAL_BYTES + 65536
MAX_PIXELS = 24_000_000


class PageMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ordinal: int = Field(ge=1, le=20)
    width: int = Field(ge=1, le=1600)
    height: int = Field(ge=1, le=1600)
    byte_size: int = Field(ge=1, le=MAX_PAGE_BYTES)
    content_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class RasterManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    renderer: str = Field(pattern=r"^(pypdfium2/5\.14\.0|Pillow/13\.0\.0)$")
    pages: list[PageMetadata] = Field(min_length=1, max_length=20)


@dataclass(frozen=True)
class RasterPage:
    metadata: PageMetadata
    content: bytes


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate raster metadata key.")
        result[key] = value
    return result


def check_webp(content, width, height):
    # Fresh RGB canvases encode as one lossy VP8 keyframe. No EXIF/XMP/ICC,
    # extended chunks, animation or embedded original formats are admitted.
    if (
        not 30 <= len(content) <= MAX_PAGE_BYTES
        or content[:4] != b"RIFF"
        or content[8:16] != b"WEBPVP8 "
        or struct.unpack_from("<I", content, 4)[0] != len(content) - 8
    ):
        raise ValueError("Invalid private raster.")
    size = struct.unpack_from("<I", content, 16)[0]
    if (
        len(content) != 20 + size + size % 2
        or size < 10
        or content[20] & 1
        or content[23:26] != b"\x9d\x01\x2a"
        or (size % 2 and content[-1] != 0)
    ):
        raise ValueError("Invalid private raster frame.")
    actual = tuple(value & 0x3FFF for value in struct.unpack_from("<HH", content, 26))
    if actual != (width, height):
        raise ValueError("Private raster dimensions differ.")


def parse_bundle(content, document_format, expected_pages):
    if not 1 <= len(content) <= MAX_OUTPUT_BYTES or not 1 <= expected_pages <= 20:
        raise ValueError("Raster output exceeds bounds.")
    expected = {"manifest.json", *(f"{i:04}.webp" for i in range(1, expected_pages + 1))}
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        entries = archive.infolist()
        if (
            len(entries) != len(expected)
            or {e.filename for e in entries} != expected
            or archive.comment
        ):
            raise ValueError("Unexpected raster members.")
        for entry in entries:
            limit = 8192 if entry.filename == "manifest.json" else MAX_PAGE_BYTES
            if (
                entry.compress_type != zipfile.ZIP_STORED
                or entry.flag_bits
                or entry.extra
                or entry.comment
                or entry.extract_version > 20
                or stat.S_IFMT(entry.external_attr >> 16) not in {0, stat.S_IFREG}
                or entry.file_size != entry.compress_size
                or not 1 <= entry.file_size <= limit
            ):
                raise ValueError("Unexpected raster encoding or size.")
        manifest = RasterManifest.model_validate(
            json.loads(archive.read("manifest.json"), object_pairs_hook=unique_keys)
        )
        if len(manifest.pages) != expected_pages or manifest.renderer.startswith("pypdfium2/") != (
            document_format == "PDF"
        ):
            raise ValueError("Raster source format/pages differ.")
        if (
            sum(p.byte_size for p in manifest.pages) > MAX_TOTAL_BYTES
            or sum(p.width * p.height for p in manifest.pages) > MAX_PIXELS
        ):
            raise ValueError("Raster aggregate exceeds bounds.")
        pages = []
        for index, metadata in enumerate(manifest.pages, 1):
            if metadata.ordinal != index:
                raise ValueError("Raster page order differs.")
            data = archive.read(f"{index:04}.webp")
            if (
                len(data) != metadata.byte_size
                or hashlib.sha256(data).hexdigest() != metadata.content_digest
            ):
                raise ValueError("Raster bytes differ.")
            check_webp(data, metadata.width, metadata.height)
            pages.append(RasterPage(metadata, data))
    validate_pages(manifest.renderer, pages, document_format, expected_pages)
    return manifest.renderer, pages


def validate_pages(renderer, pages, document_format, expected_pages):
    if not isinstance(pages, list) or not all(isinstance(page, RasterPage) for page in pages):
        raise ValueError("Invalid raster generation.")
    manifest = RasterManifest.model_validate(
        {"renderer": renderer, "pages": [page.metadata.model_dump() for page in pages]}
    )
    if len(pages) != expected_pages or renderer.startswith("pypdfium2/") != (
        document_format == "PDF"
    ):
        raise ValueError("Raster generation source differs.")
    if (
        sum(p.byte_size for p in manifest.pages) > MAX_TOTAL_BYTES
        or sum(p.width * p.height for p in manifest.pages) > MAX_PIXELS
    ):
        raise ValueError("Raster generation exceeds bounds.")
    for index, page in enumerate(pages, 1):
        metadata = manifest.pages[index - 1]
        if (
            metadata.ordinal != index
            or len(page.content) != metadata.byte_size
            or hashlib.sha256(page.content).hexdigest() != metadata.content_digest
        ):
            raise ValueError("Raster generation bytes differ.")
        check_webp(page.content, metadata.width, metadata.height)
