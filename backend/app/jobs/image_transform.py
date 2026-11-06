"""Timed child process used after scanning; no DB/config secrets are loaded here."""

import argparse
import io
import json
import os
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

from app.services.image_check import MAX_PHOTO_BYTES, inspect_image


def transform(content: bytes, output: Path):
    root = Path(__file__).resolve().parents[3]
    destination = output.resolve()
    if not any(destination.is_relative_to(root / name) for name in (".cache", ".local")):
        raise ValueError("Invalid private output directory.")
    if not re.fullmatch(r"[a-f0-9]{32}\.webp", output.name) or output.is_symlink():
        raise ValueError("Invalid derivative key.")
    inspect_image(content)
    with Image.open(io.BytesIO(content), formats=("JPEG", "PNG", "WEBP")) as original:
        oriented = ImageOps.exif_transpose(original)
        try:
            oriented.thumbnail((1600, 1600))
            # A fresh canvas prevents EXIF/GPS/XMP/ICC/comment inheritance.
            with Image.new("RGB", oriented.size, "white") as clean:
                if oriented.mode in {"RGBA", "LA"} or "transparency" in oriented.info:
                    with oriented.convert("RGBA") as rgba:
                        clean.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    clean.paste(oriented.convert("RGB"))
                with destination.open("xb") as target:
                    clean.save(
                        target,
                        format="WEBP",
                        quality=80,
                        method=4,
                        exif=b"",
                        icc_profile=b"",
                        xmp=b"",
                    )
                    target.flush()
                    os.fsync(target.fileno())
                return {"width": clean.width, "height": clean.height}
        finally:
            oriented.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        payload = sys.stdin.buffer.read(MAX_PHOTO_BYTES + 1)
        print(json.dumps(transform(payload, arguments.output)))
    except Exception:
        # No input bytes, EXIF, file names or exception text go to worker logs.
        print("Image conversion failed.", file=sys.stderr)
        raise SystemExit(1) from None
