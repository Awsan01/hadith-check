"""OCR evaluation on rendered images.

Items come from the text test set (and its negatives); a separate OCR dev set, rendered
the same way from the text dev set, is used only to choose the low-confidence cut-off.
Each is rendered with a seeded, recorded spec (font, size, width, dark mode, rotation,
noise, JPEG quality), read with the production OCR engine and checked with the
production pipeline and thresholds.
Images are regenerated from the dataset file, so only the JSONL is committed.

Reported: character error rate (CER) of the OCR on normalized text, and the same
retrieval and decision metrics as the text report, plus end-to-end latency per image.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

from hadith_check.core.normalize import normalize
from hadith_check.evaluation.datasets import EvalItem, MatchType
from hadith_check.evaluation.render import parse_notes, random_spec, render, spec_notes

__all__ = [
    "BAD_CER",
    "OcrSample",
    "build_ocr_items",
    "cer",
    "choose_low_confidence",
    "ensure_images",
]

BAD_CER = 0.25  # a reading with a higher character error rate is a bad reading
MAX_GOOD_FLAGGED = 0.10  # share of good readings the low-confidence cut-off may reject

OCR_COUNTS = {
    ("ar", "positive"): 120,
    ("tr", "positive"): 40,
    ("en", "positive"): 40,
    ("ar", "negative"): 20,
    ("tr", "negative"): 10,
    ("en", "negative"): 10,
}
MAX_RENDER_CHARS = 900  # a long screenshot; longer texts are cut at a word boundary


@dataclass(slots=True)
class OcrSample:
    item: EvalItem
    ocr_text: str
    ocr_ms: float


def cer(reference: str, hypothesis: str) -> float:
    """Character error rate on normalized text (Levenshtein distance / reference length)."""
    from rapidfuzz.distance import Levenshtein

    ref, hyp = normalize(reference), normalize(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    return float(Levenshtein.distance(ref, hyp)) / len(ref)


def _cut(text: str, limit: int = MAX_RENDER_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[: text.rfind(" ", 0, limit)]


def choose_low_confidence(rows: list[tuple[float, float]]) -> dict[str, float]:
    """Low-confidence cut-off from (confidence, CER) pairs of one OCR model set on the
    OCR dev set: the highest cut-off that rejects at most ``MAX_GOOD_FLAGGED`` of the
    good readings (CER <= ``BAD_CER``), and never above the most confident bad reading
    (no point rejecting good readings when there is nothing left to catch)."""
    good = sorted(c for c, e in rows if e <= BAD_CER)
    bad = [c for c, e in rows if e > BAD_CER and c >= 0]
    if not good or not bad:
        return {"cutoff": 0.0, "bad_flagged": 0.0, "good_flagged": 0.0}
    k = int(MAX_GOOD_FLAGGED * len(good))  # this many good readings may fall below
    cutoff = min(good[k] if k < len(good) else good[-1], round(max(bad) + 0.1, 1))
    return {
        "cutoff": round(float(cutoff), 1),
        "bad_flagged": sum(c < cutoff for c in bad) / len(bad) if bad else 0.0,
        "good_flagged": sum(c < cutoff for c in good) / len(good),
        "good": float(len(good)),
        "bad": float(len(bad)),
    }


def build_ocr_items(
    test_items: list[EvalItem],
    seed: int = 20261220,
    prefix: str = "ocr",
    folder: str = "data/eval/ocr",
) -> list[EvalItem]:
    """Pick OCR items from a text set; each records its render spec in ``notes``."""
    rng = random.Random(seed)
    pools: dict[tuple[str, str], list[EvalItem]] = {}
    for it in test_items:
        if it.match_type in (MatchType.MERGED, MatchType.REWORDED):
            continue  # images show real text: no synthetic typos, one hadith per image
        kind = "negative" if it.is_negative else "positive"
        pools.setdefault((it.lang, kind), []).append(it)
    out: list[EvalItem] = []
    for (lang, kind), n in OCR_COUNTS.items():
        pool = sorted(pools.get((lang, kind), []), key=lambda x: x.id)
        rng.shuffle(pool)
        for src in pool[:n]:
            spec = random_spec(rng, lang)
            item_id = f"{prefix}-{len(out):04d}"
            out.append(
                EvalItem(
                    id=item_id,
                    lang=lang,
                    match_type=MatchType.NOT_IN_CORPUS
                    if src.match_type is MatchType.NOT_IN_CORPUS
                    else MatchType.NOT_HADITH
                    if src.match_type is MatchType.NOT_HADITH
                    else MatchType.OCR,
                    gold_hadith_ids=list(src.gold_hadith_ids),
                    input_text=_cut(src.input_text or ""),
                    image_path=f"{folder}/{item_id}.jpg",
                    notes=f"from {src.id} ({src.match_type.value}); {spec_notes(spec)}",
                )
            )
    return out


def ensure_images(items: list[EvalItem], root: Path) -> int:
    """Render any missing image from its recorded spec; returns how many were made."""
    made = 0
    for it in items:
        if not it.image_path:
            continue
        path = root / it.image_path
        if path.exists():
            continue
        spec = parse_notes(it.notes.split("; ", 1)[1])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(render(it.input_text or "", it.lang, spec, seed=int(it.id.split("-")[1])))
        made += 1
    return made
