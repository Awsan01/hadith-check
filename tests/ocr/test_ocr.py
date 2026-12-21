"""OCR tests on generated images (needs the tesseract binary with ara/tur/eng)."""

from __future__ import annotations

import io
import random
import shutil

import cv2
import numpy as np
import pytest
from PIL import Image

from hadith_check.core.normalize import normalize
from hadith_check.evaluation.render import RenderSpec, parse_notes, random_spec, render, spec_notes
from hadith_check.ocr.engine import TesseractEngine
from hadith_check.ocr.image import MAX_PIXELS, ImageError, decode_image, sniff_format
from hadith_check.ocr.preprocess import binarize, estimate_skew, preprocess, rotate, upscale

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract missing")

AR = "إنما الأعمال بالنيات وإنما لكل امرئ ما نوى"
EN = "Actions are judged by intentions and every person will get what he intended"


def _png(arr: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", arr)
    assert ok
    return buf.tobytes()


def test_sniff_and_reject_formats() -> None:
    img = np.full((20, 30, 3), 255, np.uint8)
    png = _png(img)
    assert sniff_format(png) == "png"
    jpg = cv2.imencode(".jpg", img)[1].tobytes()
    assert sniff_format(jpg) == "jpeg"
    webp = cv2.imencode(".webp", img)[1].tobytes()
    assert sniff_format(webp) == "webp"
    gif = b"GIF89a" + b"\0" * 20
    with pytest.raises(ImageError, match="unsupported"):
        decode_image(gif)
    with pytest.raises(ImageError, match="too_large"):
        decode_image(png + b"\0" * (5 * 1024 * 1024))
    with pytest.raises(ImageError, match="unreadable"):
        decode_image(b"\x89PNG\r\n\x1a\n" + b"garbage")
    assert decode_image(png).shape == (20, 30, 3)


def test_rejects_decompression_bomb() -> None:
    big = Image.new("1", (8000, 6000))  # 48 MP but tiny as a 1-bit PNG
    buf = io.BytesIO()
    big.save(buf, format="PNG")
    assert MAX_PIXELS < 8000 * 6000
    with pytest.raises(ImageError, match="too_large"):
        decode_image(buf.getvalue())


def test_upscale_and_binarize_dark_mode() -> None:
    gray = np.full((300, 400), 30, np.uint8)
    cv2.putText(gray, "TEXT", (20, 150), cv2.FONT_HERSHEY_SIMPLEX, 3, 230, 6)
    up, scale = upscale(gray)
    assert scale > 1
    assert max(up.shape) <= 2000
    bw, inverted = binarize(up)
    assert inverted
    assert np.mean(bw) > 200  # mostly white background after inversion


def test_deskew_recovers_rotation() -> None:
    img = Image.open(
        io.BytesIO(render(EN * 3, "en", RenderSpec("dejavu", 28, 900, False, 0, 0, 95), 1))
    )
    gray = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY)
    bw, _ = binarize(gray)
    skewed = rotate(bw, 4.0)
    assert estimate_skew(skewed) == pytest.approx(-4.0, abs=0.5)
    assert abs(estimate_skew(bw)) <= 0.5


def test_render_notes_roundtrip() -> None:
    spec = random_spec(random.Random(1), "ar")
    assert parse_notes(spec_notes(spec)) == spec


@needs_tesseract
@pytest.mark.parametrize(
    ("text", "lang", "font"),
    [(AR, "ar", "noto-naskh"), (EN, "en", "dejavu")],
)
def test_tesseract_reads_rendered_text(text: str, lang: str, font: str) -> None:
    data = render(text, lang, RenderSpec(font, 32, 900, False, 1.5, 4.0, 85), seed=3)
    res = TesseractEngine().recognize(decode_image(data))
    assert res.engine == "tesseract"
    assert res.langs == ("ara" if lang == "ar" else "tur+eng")
    got, want = set(normalize(res.text).split()), set(normalize(text).split())
    assert len(got & want) / len(want) >= 0.7


@needs_tesseract
def test_preprocess_dark_mode_screenshot() -> None:
    data = render(EN, "en", RenderSpec("dejavu", 30, 900, True, 0, 0, 90), seed=2)
    pre = preprocess(decode_image(data))
    assert pre.inverted


@needs_tesseract
def test_short_latin_line_is_not_read_as_arabic() -> None:
    from hadith_check.smoke import _png_with_text

    res = TesseractEngine().recognize(
        decode_image(_png_with_text("Actions are judged by intentions"))
    )
    assert "intentions" in res.text.lower()
    assert res.langs == "tur+eng"


def test_low_confidence_is_per_model_set() -> None:
    from hadith_check.ocr.engine import LOW_CONFIDENCE, OcrResult, is_low_confidence

    cut = LOW_CONFIDENCE["ara"]
    assert is_low_confidence(OcrResult("نص", cut - 1, "tesseract", "ara"))
    assert not is_low_confidence(OcrResult("نص", cut + 1, "tesseract", "ara"))
    latin = LOW_CONFIDENCE["tur+eng"]
    assert is_low_confidence(OcrResult("text", latin - 1, "tesseract", "tur+eng"))
    assert not is_low_confidence(OcrResult("text", latin + 1, "tesseract", "tur+eng"))
    assert not is_low_confidence(OcrResult("text", 5.0, "tesseract", "unknown"))  # no cut-off
    assert not is_low_confidence(OcrResult("", -1.0, "tesseract", "ara"))  # unknown: no text
