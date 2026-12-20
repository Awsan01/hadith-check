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


# --- Logistic decision model -----------------------------------------------------


@dataclass(frozen=True, slots=True)
class LabeledSegment:
    x: dict[str, float]  # core.decision.features(candidates)
    top_correct: bool
    negative: bool


def fit_logistic(
    x: np.ndarray, y: np.ndarray, l2: float = 1.0, steps: int = 3000, lr: float = 0.1
) -> tuple[np.ndarray, float, np.ndarray, np.ndarray]:
    """L2-regularized logistic regression by gradient descent on standardized features.
    Returns (weights, bias, mean, std) in standardized space."""
    mean = x.mean(axis=0)
    std = x.std(axis=0)
    std[std == 0] = 1.0
    z = (x - mean) / std
    w = np.zeros(z.shape[1])
    b = 0.0
    n = len(y)
    for _ in range(steps):
        p = 1.0 / (1.0 + np.exp(-(z @ w + b)))
        g = p - y
        w -= lr * (z.T @ g / n + l2 * w / n)
        b -= lr * float(g.mean())
    return w, b, mean, std


def _predict(
    x: np.ndarray, w: np.ndarray, b: float, mean: np.ndarray, std: np.ndarray
) -> np.ndarray:
    result: np.ndarray = 1.0 / (1.0 + np.exp(-(((x - mean) / std) @ w + b)))
    return result


def calibrate_model(
    segs: list[LabeledSegment],
    target: float = 0.97,
    neg_keep: float = 0.90,
    folds: int = 5,
    seed: int = 7,
) -> tuple[Thresholds, dict[str, float]]:
    """Fit the decision model on dev segments.

    Cut-offs are chosen on out-of-fold probabilities (each segment scored by a model
    that did not see it), which is less optimistic than choosing them in-sample:
    FOUND = lowest probability whose FOUND precision is >= ``target``; CLOSEST = the
    ``neg_keep`` quantile of the negatives' probabilities.
    """
    from hadith_check.core.decision import FEATURES

    x = np.array([[s.x[k] for k in FEATURES] for s in segs], dtype=float)
    y = np.array([float(s.top_correct) for s in segs])
    neg = np.array([s.negative for s in segs])
    rng = np.random.default_rng(seed)
    fold = rng.integers(0, folds, size=len(segs))
    oof = np.zeros(len(segs))
    for f in range(folds):
        tr, te = fold != f, fold == f
        w, b, m, sd = fit_logistic(x[tr], y[tr])
        oof[te] = _predict(x[te], w, b, m, sd)

    found_prob = 1.01
    best_n = 0
    for t in np.unique(np.round(oof, 4))[::-1]:
        sel = oof >= t
        n = int(sel.sum())
        if n and (y[sel].mean() >= target) and n > best_n:
            found_prob, best_n = float(t), n
    neg_p = oof[neg] if neg.any() else np.array([0.0])
    closest_prob = min(float(np.quantile(neg_p, neg_keep)) + 1e-4, found_prob)

    w, b, m, sd = fit_logistic(x, y)
    # Fold the standardization into raw-feature weights.
    raw_w = w / sd
    model = {k: round(float(v), 6) for k, v in zip(FEATURES, raw_w, strict=True)}
    model["bias"] = round(float(b - float((w * m / sd).sum())), 6)
    sel = oof >= found_prob
    th = Thresholds(
        model=model,
        found_prob=round(found_prob, 4),
        closest_prob=round(closest_prob, 4),
    )
    stats = {
        "dev_segments": float(len(segs)),
        "dev_found_correct": float((y[sel] == 1).sum()),
        "dev_found_precision": float(y[sel].mean()) if sel.any() else float("nan"),
        "target_precision": target,
        "negative_keep": neg_keep,
        "folds": float(folds),
    }
    return th, stats
