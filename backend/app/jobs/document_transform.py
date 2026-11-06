"""Timed, secret-free document rasterizer. stdout carries only a bounded bundle."""

import hashlib
import io
import json
import math
import sys
import zipfile
from importlib.metadata import version

from PIL import Image, ImageOps

from app.services.evidence_raster import MAX_PAGE_BYTES, MAX_PIXELS, MAX_TOTAL_BYTES
from app.services.image_check import MAX_PHOTO_BYTES, inspect_image


def encode(image):
    with Image.new("RGB", image.size, "white") as canvas:
        if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
            with image.convert("RGBA") as rgba:
                canvas.paste(rgba, mask=rgba.getchannel("A"))
        else:
            with image.convert("RGB") as rgb:
                canvas.paste(rgb)
        data = io.BytesIO()
        canvas.save(data, format="WEBP", quality=80, method=4, exif=b"", xmp=b"", icc_profile=b"")
        result = data.getvalue()
        if not 1 <= len(result) <= MAX_PAGE_BYTES:
            raise ValueError("Raster page is too large.")
        return canvas.width, canvas.height, result


def pdf_pages(content):
    import pypdfium2 as pdfium
    from pypdf import PdfReader

    parsed = PdfReader(io.BytesIO(content), strict=True)
    if parsed.is_encrypted:
        raise ValueError("Encrypted PDFs are not supported.")
    catalog = parsed.trailer["/Root"]
    if any(
        key in catalog
        for key in ("/AcroForm", "/OpenAction", "/AA", "/Names", "/Collection", "/AF")
    ) or any(page.get("/Annots") or page.get("/AA") or page.get("/AF") for page in parsed.pages):
        raise ValueError("Interactive or annotated PDFs require a separate approved procedure.")

    with pdfium.PdfDocument(content) as document:
        count = len(document)
        if not 1 <= count <= 20:
            raise ValueError("PDF page count exceeds bounds.")
        # Never initialize forms, scripting callbacks, attachments or a form env.
        for index in range(count):
            page = document[index]
            try:
                width, height = page.get_size()
                if not all(math.isfinite(v) and 1 <= v <= 20000 for v in (width, height)):
                    raise ValueError("PDF page canvas exceeds bounds.")
                # Leave room for integer rounding and enforce the aggregate below.
                scale = min(
                    1.5,
                    1598 / max(width, height),
                    math.sqrt((MAX_PIXELS - 100000) / count / width / height),
                )
                bitmap = page.render(
                    scale=scale, may_draw_forms=False, draw_annots=False, limit_image_cache=True
                )
                try:
                    if bitmap.width > 1600 or bitmap.height > 1600:
                        raise ValueError("PDF raster dimensions exceed bounds.")
                    with bitmap.to_pil() as image:
                        yield encode(image)
                finally:
                    bitmap.close()
            finally:
                page.close()


def image_pages(content):
    inspect_image(content)
    with Image.open(io.BytesIO(content), formats=("JPEG", "PNG", "WEBP")) as original:
        with ImageOps.exif_transpose(original) as oriented:
            oriented.thumbnail((1600, 1600))
            yield encode(oriented)


def transform(content):
    if not 1 <= len(content) <= MAX_PHOTO_BYTES:
        raise ValueError("Document input exceeds bounds.")
    is_pdf = content.startswith(b"%PDF-")
    renderer = ("pypdfium2/" + version("pypdfium2")) if is_pdf else ("Pillow/" + version("pillow"))
    pages = pdf_pages(content) if is_pdf else image_pages(content)
    total, pixels, metadata = 0, 0, []
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
        for index, (width, height, data) in enumerate(pages, 1):
            total += len(data)
            pixels += width * height
            if index > 20 or total > MAX_TOTAL_BYTES or pixels > MAX_PIXELS:
                raise ValueError("Document raster aggregate exceeds bounds.")
            archive.writestr(f"{index:04}.webp", data)
            metadata.append(
                {
                    "ordinal": index,
                    "width": width,
                    "height": height,
                    "byte_size": len(data),
                    "content_digest": hashlib.sha256(data).hexdigest(),
                }
            )
        archive.writestr(
            "manifest.json", json.dumps({"renderer": renderer, "pages": metadata}).encode()
        )
    return output.getvalue()


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(transform(sys.stdin.buffer.read(MAX_PHOTO_BYTES + 1)))
    except Exception:
        # No parser diagnostic, input, filename or private configuration is logged.
        raise SystemExit(1) from None
