"""OpenCV preprocessing for OCR: grayscale, upscale, binarize, deskew."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

__all__ = ["Preprocessed", "binarize", "estimate_skew", "preprocess", "rotate", "upscale"]

TARGET_LONG_SIDE = 2000  # Tesseract reads best at ~30 px x-height
MAX_UPSCALE = 2.5
MAX_SKEW_DEG = 8.0


@dataclass(frozen=True, slots=True)
class Preprocessed:
    image: np.ndarray  # binary uint8, dark text on white
    skew_deg: float
    scale: float
    inverted: bool  # True if the input was dark mode (light text on dark)


def to_gray(img: np.ndarray) -> np.ndarray:
    return img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def upscale(gray: np.ndarray) -> tuple[np.ndarray, float]:
    long_side = max(gray.shape[:2])
    scale = min(MAX_UPSCALE, TARGET_LONG_SIDE / long_side) if long_side else 1.0
    if scale <= 1.05:
        return gray, 1.0
    out = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return out, scale


def binarize(gray: np.ndarray) -> tuple[np.ndarray, bool]:
    """Otsu threshold to dark text on white; dark-mode screenshots are inverted."""
    inverted = float(np.mean(gray)) < 127.0
    g = cv2.bitwise_not(gray) if inverted else gray
    g = cv2.GaussianBlur(g, (3, 3), 0)
    _, bw = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return bw, inverted


def rotate(img: np.ndarray, deg: float, border: int = 255) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), deg, 1.0)
    return cv2.warpAffine(
        img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=border
    )


def estimate_skew(bw: np.ndarray, max_deg: float = MAX_SKEW_DEG, step: float = 0.25) -> float:
    """Angle that makes text lines horizontal, by maximizing the variance of row sums
    (projection profile) on a downscaled copy. Returns degrees to rotate by."""
    ink = (bw < 128).astype(np.float32)
    h, w = ink.shape
    f = min(1.0, 600.0 / max(h, w))
    small = cv2.resize(ink, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else ink
    if small.sum() < 10:
        return 0.0

    def score(deg: float) -> float:
        r = rotate(small, deg, border=0)
        return float(np.var(r.sum(axis=1)))

    angles = np.arange(-max_deg, max_deg + 1e-9, step)
    scores = [score(a) for a in angles]
    best = float(angles[int(np.argmax(scores))])
    return 0.0 if abs(best) < step else best


def preprocess(img: np.ndarray) -> Preprocessed:
    gray, scale = upscale(to_gray(img))
    bw, inverted = binarize(gray)
    skew = estimate_skew(bw)
    if skew:
        bw = rotate(bw, skew)
    return Preprocessed(bw, skew, scale, inverted)
