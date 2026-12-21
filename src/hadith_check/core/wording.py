"""Near-identical wording between two hadith texts (policy Q9 in docs/RELIGIOUS_REVIEW.md).

Many hadiths are recorded in several collections with slightly different wording. The
decision may group such texts with the top match and list them as "similar wording also
in", but only when the wording is near-identical. The measure is deliberately strict
and symmetric:

    similarity = 2 * (words in common, in the same order) / (words in a + words in b)

computed on normalized Arabic matn (``core.normalize``), in both directions, keeping the
lower value. A short text that is only a fragment of a longer one scores low, because
the unmatched rest of the longer text counts against it. The cut-off is calibrated on
the dev set (``evaluation.run``) and stored with the decision model in
``search/thresholds.json``.

This only measures wording. It never says that two texts are "the same hadith".
"""

from __future__ import annotations

from difflib import SequenceMatcher

__all__ = ["MIN_WORDS", "wording_similarity"]

MIN_WORDS = 6  # shorter texts are too short to call near-identical


def _ratio(a: list[str], b: list[str]) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def wording_similarity(a: str, b: str, floor: float = 0.5) -> float:
    """Word-sequence similarity of two normalized texts, 0..1.

    Returns 0.0 when either text has fewer than ``MIN_WORDS`` words, or when a cheap
    upper bound already shows the similarity is below ``floor`` (only values at or above
    ``floor`` are ever compared with the calibrated cut-off).
    """
    wa, wb = a.split(), b.split()
    if len(wa) < MIN_WORDS or len(wb) < MIN_WORDS:
        return 0.0
    sm = SequenceMatcher(None, wa, wb, autojunk=False)
    if sm.real_quick_ratio() < floor or sm.quick_ratio() < floor:
        return 0.0
    return min(sm.ratio(), _ratio(wb, wa))
