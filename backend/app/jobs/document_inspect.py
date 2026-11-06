"""Untrusted format admission in a timed child; never scans, renders or sanitizes."""

import io
import json
import logging
import sys

from pypdf import PdfReader

from app.services.image_check import MAX_PHOTO_BYTES, inspect_image


def inspect(content):
    if not 0 < len(content) <= MAX_PHOTO_BYTES:
        raise ValueError("Document size.")
    if content.startswith(b"%PDF-"):
        reader = PdfReader(io.BytesIO(content), strict=True)
        if reader.is_encrypted:
            raise ValueError("Encrypted document.")
        pages = len(reader.pages)
        if not 1 <= pages <= 20:
            raise ValueError("Page count.")
        for page in reader.pages:
            # Resolve required page objects; do not decode streams or extract private text.
            if page.get("/Type") != "/Page" or len(page.mediabox) != 4:
                raise ValueError("Invalid page.")
        return {"document_format": "PDF", "width": None, "height": None, "pages": pages}
    image = inspect_image(content)
    return {
        "document_format": image["image_format"],
        "width": image["width"],
        "height": image["height"],
        "pages": None,
    }


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    try:
        result = inspect(sys.stdin.buffer.read(MAX_PHOTO_BYTES + 1))
        sys.stdout.write(json.dumps(result))
    except Exception:
        # Parser diagnostics can contain private document data; never forward them.
        raise SystemExit(1) from None
