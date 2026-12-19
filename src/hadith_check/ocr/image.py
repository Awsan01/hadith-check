"""Image intake: format sniffing, size limits and safe decoding (in memory only)."""

from __future__ import annotations

import io

import cv2
import numpy as np
from PIL import Image

from hadith_check.schemas import MAX_IMAGE_BYTES

__all__ = ["MAX_IMAGE_BYTES", "MAX_PIXELS", "ImageError", "decode_image", "sniff_format"]

MAX_PIXELS = 40_000_000  # guards against decompression bombs


class ImageError(ValueError):
    """Rejected image; ``code`` is one of too_large, unsupported, unreadable."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def sniff_format(data: bytes) -> str | None:
    """JPEG, PNG or WEBP by magic bytes; anything else is ``None``."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def decode_image(data: bytes) -> np.ndarray:
    """Validate and decode to a BGR array. Nothing is written to disk."""
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageError("too_large")
    if sniff_format(data) is None:
        raise ImageError("unsupported")
    try:
        with Image.open(io.BytesIO(data)) as im:  # reads the header only
            w, h = im.size
    except Exception as exc:
        raise ImageError("unreadable") from exc
    if w * h > MAX_PIXELS:
        raise ImageError("too_large")
    img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ImageError("unreadable")
    return img
