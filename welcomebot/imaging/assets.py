"""Safe decoding of user-supplied images."""
from __future__ import annotations

import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 16_000_000
FORMATS = {"PNG", "JPEG", "WEBP", "GIF"}


class ImageError(ValueError):
    pass


def open_image(data: bytes) -> Image.Image:
    if len(data) > MAX_UPLOAD_BYTES:
        raise ImageError("Images must be 8 MB or smaller.")
    try:
        image = Image.open(io.BytesIO(data))
        if image.format not in FORMATS:
            raise ImageError("Use a PNG, JPG, WEBP or GIF image.")
        if image.width * image.height > MAX_PIXELS:
            raise ImageError("That image has too many pixels (maximum 16 megapixels).")
        image.load()
        return ImageOps.exif_transpose(image).convert("RGBA")
    except ImageError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ImageError("That file is not a readable image.") from None


def prepare_upload(data: bytes, max_side: int) -> bytes:
    """Validate, strip metadata, downscale and re-encode an upload as PNG."""
    image = open_image(data)
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()
