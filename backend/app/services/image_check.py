"""Pure image admission checks, light enough for short-lived child processes.

Imports only the standard library and Pillow, so the timed inspection and transform
children start quickly. Web code turns ImageRejected into an HTTP error (photo.py).
"""

import hashlib
import io
import warnings

from PIL import Image, UnidentifiedImageError

MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_PHOTO_PIXELS = 24_000_000
FORMATS = ("JPEG", "PNG", "WEBP")


class ImageRejected(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def inspect_image(content: bytes) -> dict:
    if not 0 < len(content) <= MAX_PHOTO_BYTES:
        raise ImageRejected(413, "Choose an image of at most 10 MiB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content), formats=FORMATS) as image:
                width, height = image.size
                image_format = image.format
                if (
                    not 1 <= width <= 12000
                    or not 1 <= height <= 12000
                    or width * height > MAX_PHOTO_PIXELS
                    or getattr(image, "n_frames", 1) != 1
                ):
                    raise ValueError("Image dimensions or frame count exceed prototype bounds.")
                image.verify()
            with Image.open(io.BytesIO(content), formats=FORMATS) as image:
                image.load()
        return dict(
            byte_size=len(content),
            width=width,
            height=height,
            image_format=image_format,
            content_digest=hashlib.sha256(content).hexdigest(),
        )
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise ImageRejected(
            422, "Choose a valid, single-frame JPEG, PNG or WebP within the image limits."
        ) from None
