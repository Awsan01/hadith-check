"""Calibrated decision: FOUND, CLOSEST or NOT_FOUND for one message segment.

Candidates are clusters of hadiths (identical normalized matn across collections), so
the same text in Bukhari and Muslim is one candidate, not two competing ones.

Two decision rules share this module:
- a small logistic model over retrieval features (``features``) that estimates the
  probability that the top candidate is the right hadith; FOUND and CLOSEST are
  probability cut-offs. Weights and cut-offs are fitted on the dev set
  (``hadith_check.evaluation.calibrate``). This is a linear formula, not a language
  model: it never produces text.
- a plain threshold rule, used when no model is configured.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path

__all__ = [
    "FEATURES",
    "Candidate",
    "Decision",
    "Status",
    "Thresholds",
    "decide",
    "features",
    "margin",
    "probability",
]

FEATURES = (
    "dense",
    "sparse",
    "lexical",
    "dense_margin",
    "sparse_margin",
    "lexical_margin",
    "agree",
    "lexical_ties",
    "rrf_margin",
    "variants",
)


class Status(StrEnum):
    FOUND = "FOUND"  # one clear match
    CLOSEST = "CLOSEST"  # possible matches: the user is asked to compare
    NOT_FOUND = "NOT_FOUND"  # nothing close enough


@dataclass(slots=True)
class Candidate:
    cluster_id: int
    hadith_ids: list[int]  # hadiths of this cluster that matched, best first
    rrf: float = 0.0
    dense: float = 0.0  # best cosine similarity of any chunk (0 if not retrieved)
    sparse: float = 0.0  # best sparse inner product
    lexical: float = 0.0  # best trigram word similarity on the normalized matn
    ranks: dict[str, int] = field(default_factory=dict)  # per-signal rank (1-based)
    rerank: float | None = None  # cross-encoder relevance 0..1, when the reranker is on
    # The same hadith as the top candidate in other words or another collection (its
    # Arabic matn contains, or is contained in, the top one's almost word for word).
    variant_of_top: bool = False


@dataclass(frozen=True, slots=True)
class Thresholds:
    found_lexical: float = 0.80
    found_dense: float = 0.85
    found_margin: float = 0.05
    closest_dense: float = 0.70
    closest_lexical: float = 0.50
    max_closest: int = 3
    # Logistic model: weights per feature plus "bias"; None means the threshold rule.
    model: dict[str, float] | None = None
    found_prob: float = 0.9
    closest_prob: float = 0.5

    @classmethod
    def load(cls, path: Path) -> Thresholds:
        data = json.loads(path.read_text(encoding="utf-8"))
        fields = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        model = fields.get("model")
        if model is not None and not (
            isinstance(model, dict) and all(isinstance(v, int | float) for v in model.values())
        ):
            raise ValueError(f"{path}: 'model' must map feature names to weights")
        return cls(**fields)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Decision:
    status: Status
    candidates: list[Candidate]  # FOUND: the match; CLOSEST: up to max_closest; else []
    probability: float | None = None  # internal only; never shown to users


def margin(candidates: list[Candidate]) -> float:
    """Dense-score gap between the top candidate and the best other candidate."""
    if not candidates:
        return 0.0
    if len(candidates) == 1:
        return candidates[0].dense
    best_other = max(c.dense for c in candidates[1:])
    return candidates[0].dense - best_other


def _gap(candidates: list[Candidate], attr: str) -> float:
    """Top score minus the best score of a *different* hadith (variants of the top one
    are the same hadith, so they do not count as competition)."""
    top = float(getattr(candidates[0], attr))
    rest = [float(getattr(c, attr)) for c in candidates[1:] if not c.variant_of_top]
    return top - max(rest) if rest else top


def features(candidates: list[Candidate]) -> dict[str, float]:
    """Retrieval features of the top candidate, relative to the others."""
    if not candidates:
        return dict.fromkeys(FEATURES, 0.0)
    top = candidates[0]
    agree = sum(1 for name in ("dense", "sparse", "lexical") if top.ranks.get(name) == 1)
    others = [c for c in candidates[1:] if not c.variant_of_top]
    ties = sum(1 for c in others if c.lexical >= top.lexical - 0.02)
    variants = sum(1 for c in candidates[1:] if c.variant_of_top)
    return {
        "dense": top.dense,
        "sparse": top.sparse,
        "lexical": top.lexical,
        "dense_margin": _gap(candidates, "dense"),
        "sparse_margin": _gap(candidates, "sparse"),
        "lexical_margin": _gap(candidates, "lexical"),
        "agree": agree / 3.0,
        "lexical_ties": math.log1p(ties),
        "rrf_margin": 100.0 * _gap(candidates, "rrf"),
        "variants": math.log1p(variants),
    }


def probability(feats: dict[str, float], model: dict[str, float]) -> float:
    z = model.get("bias", 0.0) + sum(model.get(k, 0.0) * v for k, v in feats.items())
    z = max(-50.0, min(50.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def decide(candidates: list[Candidate], th: Thresholds) -> Decision:
    """Decide on candidates already ordered by fused rank (best first)."""
    if not candidates:
        return Decision(Status.NOT_FOUND, [])
    if th.model is not None:
        p = probability(features(candidates), th.model)
        if p >= th.found_prob:
            return Decision(Status.FOUND, [candidates[0]], p)
        if p >= th.closest_prob:
            return Decision(Status.CLOSEST, candidates[: th.max_closest], p)
        return Decision(Status.NOT_FOUND, [], p)
    top = candidates[0]
    if top.lexical >= th.found_lexical or (
        top.dense >= th.found_dense and margin(candidates) >= th.found_margin
    ):
        return Decision(Status.FOUND, [top])
    close = [
        c for c in candidates if c.dense >= th.closest_dense or c.lexical >= th.closest_lexical
    ]
    if close:
        return Decision(Status.CLOSEST, close[: th.max_closest])
    return Decision(Status.NOT_FOUND, [])
