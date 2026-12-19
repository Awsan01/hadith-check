"""Calibrate decision thresholds on the dev set.

FOUND thresholds: grid search for the rule
``lexical >= L or (dense >= D and margin >= M)`` maximizing the number of correct FOUND
segments subject to FOUND precision >= ``target`` (set above the 0.95 release gate to
leave a safety margin for the unseen test set).

CLOSEST thresholds: the lowest dense / lexical cut-offs that keep at least
``neg_keep`` of negative segments at NOT_FOUND.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from hadith_check.core.decision import Thresholds

__all__ = ["SegmentFeatures", "calibrate"]


@dataclass(frozen=True, slots=True)
class SegmentFeatures:
    lexical: float
    dense: float
    margin: float
    top_correct: bool  # top candidate is a gold cluster
    negative: bool  # the item has no gold (not_hadith / not_in_corpus)


def _grid(lo: float, hi: float, step: float) -> list[float]:
    return [round(x, 3) for x in np.arange(lo, hi + 1e-9, step)]


def calibrate(
    feats: list[SegmentFeatures], target: float = 0.97, neg_keep: float = 0.90
) -> tuple[Thresholds, dict[str, float]]:
    lex = np.array([f.lexical for f in feats])
    den = np.array([f.dense for f in feats])
    mar = np.array([f.margin for f in feats])
    ok = np.array([f.top_correct for f in feats])
    neg = np.array([f.negative for f in feats])

    best: tuple[int, float, float, float, float] | None = None  # (n_correct, prec, L, D, M)
    for lt in [*_grid(0.50, 1.00, 0.02), 1.01]:
        by_lex = lex >= lt
        for dt in [*_grid(0.60, 1.00, 0.01), 1.01]:
            by_dense = den >= dt
            for mt in _grid(0.00, 0.20, 0.01):
                found = by_lex | (by_dense & (mar >= mt))
                n = int(found.sum())
                if n == 0:
                    continue
                correct = int((found & ok).sum())
                prec = correct / n
                if prec >= target and (best is None or correct > best[0]):
                    best = (correct, prec, lt, dt, mt)
    if best is None:
        found_lex, found_dense, found_margin, prec = 1.01, 1.01, 1.0, float("nan")
        n_correct = 0
    else:
        n_correct, prec, found_lex, found_dense, found_margin = best

    neg_dense = den[neg] if neg.any() else np.array([0.0])
    neg_lex = lex[neg] if neg.any() else np.array([0.0])
    closest_dense = float(np.quantile(neg_dense, neg_keep)) + 0.005
    closest_lex = float(np.quantile(neg_lex, neg_keep)) + 0.005
    th = Thresholds(
        found_lexical=round(found_lex, 3),
        found_dense=round(found_dense, 3),
        found_margin=round(found_margin, 3),
        closest_dense=round(min(closest_dense, found_dense), 3),
        closest_lexical=round(min(max(closest_lex, 0.3), found_lex), 3),
    )
    stats = {
        "dev_segments": float(len(feats)),
        "dev_found_correct": float(n_correct),
        "dev_found_precision": float(prec),
        "target_precision": target,
        "negative_keep": neg_keep,
    }
    return th, stats
