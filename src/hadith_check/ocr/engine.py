"""OCR engines behind one interface, so PaddleOCR can be added later.

The Tesseract engine first detects the script (Arabic or Latin) with Tesseract's own
script detection, then reads with the matching language models, because mixing
Arabic and Latin models in one pass lowers accuracy on both.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import pytesseract

from hadith_check.errors import CheckTimeoutError
from hadith_check.ocr.preprocess import preprocess

__all__ = [
    "LOW_CONFIDENCE",
    "OcrEngine",
    "OcrResult",
    "OcrTimeoutError",
    "TesseractEngine",
    "is_low_confidence",
]

_WS = re.compile(r"[ \t]+")
# Tesseract's OpenMP threads fight each other (and the API's other work) on small
# servers; one thread per process is faster in practice.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")


class OcrTimeoutError(CheckTimeoutError):
    pass


# Mean word confidence (0..100), per model set, below which a reading is too unreliable
# to search: the reply shows the text read and asks the user to send the text instead.
# Chosen on the OCR dev set (rendered images of dev items, never the OCR test set): per
# model set, the highest cut-off that rejects at most 10% of the good readings (CER <=
# 0.25), and never above the most confident bad reading (eval/reports/2026-12-21-ocr-dev.md).
# For the Latin models that is just above their one bad reading on the dev set (an
# Arabic image read as Latin text); no good Latin reading was below it.
LOW_CONFIDENCE: dict[str, float] = {"ara": 50.7, "tur+eng": 40.1}

# Confidence points by which a Latin reading must beat the Arabic one when the script is
# unknown (0 wrong picks on the 52 ambiguous images of the OCR evaluation set; see
# eval/reports/README.md).
LATIN_MARGIN = 20.0


@dataclass(frozen=True, slots=True)
class OcrResult:
    text: str
    confidence: float  # mean word confidence, 0..100 (-1 if unknown)
    engine: str
    langs: str
    skew_deg: float = 0.0


class OcrEngine(Protocol):
    name: str

    def recognize(self, image: np.ndarray) -> OcrResult: ...


class TesseractEngine:
    name = "tesseract"

    def __init__(self, psm: int = 3, timeout: float = 12.0) -> None:
        self.psm = psm
        self.timeout = timeout

    def _script(self, bw: np.ndarray) -> str:
        """Tesseract's script detection; "unknown" when it cannot tell (short texts)."""
        try:
            osd = pytesseract.image_to_osd(bw, config="--psm 0", timeout=self.timeout)
        except pytesseract.TesseractError:
            return "unknown"
        except RuntimeError as exc:  # pytesseract signals its timeout this way
            raise OcrTimeoutError from exc
        m = re.search(r"Script:\s*(\w+)", osd)
        conf = re.search(r"Script confidence:\s*([\d.]+)", osd)
        if m is None or (conf is not None and float(conf.group(1)) < 1.0):
            return "unknown"
        return m.group(1)

    def _read(self, bw: np.ndarray, langs: str) -> tuple[str, float]:
        try:
            data = pytesseract.image_to_data(
                bw,
                lang=langs,
                config=f"--oem 1 --psm {self.psm}",
                timeout=self.timeout,
                output_type=pytesseract.Output.DICT,
            )
        except RuntimeError as exc:
            raise OcrTimeoutError from exc
        lines: dict[tuple[int, int, int], list[str]] = {}
        confs: list[float] = []
        for i, word in enumerate(data["text"]):
            word = (word or "").strip()
            if not word:
                continue
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines.setdefault(key, []).append(word)
            c = float(data["conf"][i])
            if c >= 0:
                confs.append(c)
        text = "\n".join(_WS.sub(" ", " ".join(ws)) for _, ws in sorted(lines.items()))
        return text.strip(), (float(np.mean(confs)) if confs else -1.0)

    def recognize(self, image: np.ndarray) -> OcrResult:
        pre = preprocess(image)
        script = self._script(pre.image)
        if script == "Arabic":
            langs = "ara"
        elif script == "Latin":
            langs = "tur+eng"
        else:
            # Unknown script (short texts): read with both model sets. The Arabic model
            # turns Latin text into Arabic-looking letters, so "is the output Arabic?" is
            # not a usable test. Latin wins only when it is clearly more confident:
            # Arabic readings of hard fonts are themselves low-confidence.
            ar_text, ar_conf = self._read(pre.image, "ara")
            la_text, la_conf = self._read(pre.image, "tur+eng")
            if la_conf > ar_conf + LATIN_MARGIN:
                return OcrResult(la_text, la_conf, self.name, "tur+eng", pre.skew_deg)
            return OcrResult(ar_text, ar_conf, self.name, "ara", pre.skew_deg)
        text, conf = self._read(pre.image, langs)
        return OcrResult(text, conf, self.name, langs, pre.skew_deg)


def is_low_confidence(result: OcrResult) -> bool:
    """True when the reading is below its model set's calibrated cut-off."""
    return 0 <= result.confidence < LOW_CONFIDENCE.get(result.langs, 0.0)
