"""Render texts as screenshot-like images for OCR evaluation.

Arabic is shaped and laid out right to left with Pillow's raqm layout engine. Variation
comes from the font, font size, width, colours (including dark mode), a small
rotation, Gaussian noise and JPEG compression, all drawn from a seeded RNG and recorded
in the item's notes so that every image can be regenerated exactly.
"""

from __future__ import annotations

import io
import random
import unicodedata
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from hadith_check.core.normalize import normalize

__all__ = ["FONTS", "RenderSpec", "random_spec", "render"]

FONTS: dict[str, dict[str, str]] = {
    "ar": {
        "noto-naskh": "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
        "noto-sans": "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
        "amiri": "/usr/share/fonts/opentype/fonts-hosny-amiri/Amiri-Regular.ttf",
        "kacst-one": "/usr/share/fonts/truetype/kacst-one/KacstOne.ttf",
        "dejavu": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    },
    "latin": {
        "dejavu": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "noto-sans": "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "noto-serif": "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf",
    },
}


FALLBACK_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


@dataclass(frozen=True, slots=True)
class RenderSpec:
    font: str
    size: int
    width: int
    dark: bool
    rotate: float
    noise: float  # std of Gaussian noise, 0..255 scale
    jpeg: int  # JPEG quality


def random_spec(rng: random.Random, lang: str) -> RenderSpec:
    fonts = FONTS["ar" if lang == "ar" else "latin"]
    return RenderSpec(
        font=rng.choice(sorted(fonts)),
        size=rng.randint(24, 36),
        width=rng.choice([720, 900, 1080]),
        dark=rng.random() < 0.2,
        rotate=round(rng.uniform(-3.0, 3.0), 2) if rng.random() < 0.5 else 0.0,
        noise=round(rng.uniform(0.0, 12.0), 1),
        jpeg=rng.randint(55, 90),
    )


@lru_cache
def _cmap(path: str) -> frozenset[int]:
    from fontTools.ttLib import TTFont

    with TTFont(path, lazy=True) as f:
        return frozenset(f.getBestCmap())


def drawable(text: str, path: str) -> str:
    """Drop what a screen would never show (format characters such as U+200F), and
    characters the font cannot draw that the search normalization ignores anyway
    (punctuation, the ligature ﷺ): phones draw those with a fallback font. A missing
    letter is an error: pick another font."""
    cmap = _cmap(path)
    out = []
    for c in text:
        cat = unicodedata.category(c)
        if cat == "Cf":
            continue
        if ord(c) in cmap or c.isspace():
            out.append(c)
        elif cat[0] in "PS" or cat == "Mn" or not normalize(c):
            continue  # e.g. punctuation, or the ligature ﷺ (removed by normalization)
        else:
            raise ValueError(f"font {path} cannot draw {c!r}")
    return "".join(out)


def _wrap(text: str, font: ImageFont.FreeTypeFont, width: int, rtl: bool) -> list[str]:
    direction = "rtl" if rtl else "ltr"
    lines: list[str] = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            cand = f"{line} {word}".strip()
            if font.getlength(cand, direction=direction) <= width or not line:
                line = cand
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def render(text: str, lang: str, spec: RenderSpec, seed: int) -> bytes:
    """Return a JPEG image of ``text``."""
    rtl = lang == "ar"
    path = FONTS["ar" if rtl else "latin"][spec.font]
    try:
        text = drawable(text, path)
    except ValueError:
        # Like a phone's font fallback: DejaVu Sans covers Latin and Arabic letters.
        path = FALLBACK_FONT
        text = drawable(text, path)
    font = ImageFont.truetype(path, spec.size, layout_engine=ImageFont.Layout.RAQM)
    pad = 32
    inner = spec.width - 2 * pad
    lines = _wrap(text, font, inner, rtl)
    line_h = int(spec.size * 1.9)
    height = 2 * pad + line_h * len(lines)
    bg, fg = ((24, 24, 24), (235, 235, 235)) if spec.dark else ((250, 250, 248), (20, 20, 20))
    img = Image.new("RGB", (spec.width, height), bg)
    draw = ImageDraw.Draw(img)
    for n, line in enumerate(lines):
        y = pad + n * line_h
        if rtl:
            w = font.getlength(line, direction="rtl")
            draw.text(
                (spec.width - pad - w, y), line, font=font, fill=fg, direction="rtl", language="ar"
            )
        else:
            draw.text((pad, y), line, font=font, fill=fg)
    if spec.rotate:
        img = img.rotate(spec.rotate, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=bg)
    arr = np.asarray(img).astype(np.float32)
    if spec.noise:
        rng = np.random.default_rng(seed)
        arr = np.clip(arr + rng.normal(0, spec.noise, arr.shape), 0, 255)
    out = io.BytesIO()
    Image.fromarray(arr.astype(np.uint8)).save(out, format="JPEG", quality=spec.jpeg)
    return out.getvalue()


def spec_notes(spec: RenderSpec) -> str:
    return ";".join(f"{k}={v}" for k, v in asdict(spec).items())


def parse_notes(notes: str) -> RenderSpec:
    kv = dict(p.split("=", 1) for p in notes.split(";") if "=" in p)
    return RenderSpec(
        font=kv["font"],
        size=int(kv["size"]),
        width=int(kv["width"]),
        dark=kv["dark"] == "True",
        rotate=float(kv["rotate"]),
        noise=float(kv["noise"]),
        jpeg=int(kv["jpeg"]),
    )


def write_image(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
