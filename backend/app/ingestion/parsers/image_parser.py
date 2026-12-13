"""PNG/JPG: verify and normalise the image before it goes to the vision model."""

from __future__ import annotations

import io

from app.config import get_settings
from app.errors import UnreadableFile


def prepare_image(data: bytes) -> tuple[bytes, tuple[int, int]]:
    """Return (jpeg_bytes, original_size). Raises UnreadableFile for bad images."""
    from PIL import Image, UnidentifiedImageError

    s = get_settings()
    Image.MAX_IMAGE_PIXELS = s.max_image_pixels
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            size = img.size
            img.load()
            if img.mode not in ("RGB", "L"):
                background = Image.new("RGB", img.size, "white")
                rgba = img.convert("RGBA")
                background.paste(rgba, mask=rgba.split()[-1])
                img = background
            else:
                img = img.convert("RGB")
            img.thumbnail((s.ocr_image_max_px, s.ocr_image_max_px))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=88)
            return buf.getvalue(), size
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise UnreadableFile("The image could not be read. It may be corrupt or too large.") from exc
