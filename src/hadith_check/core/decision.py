"""Calibrated decision: FOUND, CLOSEST or NOT_FOUND for one message segment.

Candidates are clusters of hadiths (identical normalized matn across collections), so
the same text in Bukhari and Muslim is one candidate, not two competing ones.

Near-identical wording (policy Q9, ``core.wording``): candidates whose Arabic matn is
near-identical to the top one's (similarity >= ``Thresholds.similar_min``, calibrated on
dev) are grouped with it. They do not count as competing answers, so the decision can
be FOUND; the reply then shows the best-matching wording of the group and lists the
others as "similar wording also in". Different hadiths are never grouped, so when the
top results are different hadiths the decision stays CLOSEST.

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
    "best_wording",
    "decide",
    "explained_share",
    "features",
    "grouped",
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
    "similar",
    "explained",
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
    # Word-sequence similarity of this candidate's Arabic matn to the top candidate's
    # (core.wording); 0 for the top candidate itself and beyond the first few.
    similar_to_top: float = 0.0
    # Top candidate only: share of the message's words found in this hadith's own texts
    # (``explained_share``). Low when a long message only contains a short hadith, the
    # pattern of a real saying wrapped in a different text. 0 until measured.
    explained: float = 0.0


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
    # Near-identical wording cut-off (Q9); None: no grouping.
    similar_min: float | None = None

    @classmethod
    def load(cls, path: Path) -> Thresholds:
        data = json.loads(path.read_text(encoding="utf-8"))
        fields = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        model = fields.get("model")
        if model is not None and not (
            isinstance(model, dict) and all(isinstance(v, int | float) for v in model.values())
        ):
            raise ValueError(f"{path}: 'model' must map feature names to weights")
        sim = fields.get("similar_min")
        if sim is not None and not (isinstance(sim, int | float) and 0.5 <= sim <= 1.0):
            raise ValueError(f"{path}: 'similar_min' must be between 0.5 and 1.0")
        return cls(**fields)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Decision:
    status: Status
    # FOUND: the best-matching wording; CLOSEST: up to max_closest different hadiths,
    # the first being the best-matching wording of the top group; NOT_FOUND: []
    candidates: list[Candidate]
    probability: float | None = None  # internal only; never shown to users
    # Near-identical wordings grouped with candidates[0] ("similar wording also in").
    similar: list[Candidate] = field(default_factory=list)


def grouped(candidates: list[Candidate], similar_min: float | None) -> list[bool]:
    """For each candidate: is its wording near-identical to the top one's (Q9)?
    The top candidate itself is never flagged."""
    if similar_min is None:
        return [False] * len(candidates)
    return [i > 0 and c.similar_to_top >= similar_min for i, c in enumerate(candidates)]


def margin(candidates: list[Candidate]) -> float:
    """Dense-score gap between the top candidate and the best other candidate."""
    if not candidates:
        return 0.0
    if len(candidates) == 1:
        return candidates[0].dense
    best_other = max(c.dense for c in candidates[1:])
    return candidates[0].dense - best_other


def _gap(candidates: list[Candidate], attr: str, group: list[bool]) -> float:
    """Top score minus the best score of a candidate outside the top's group
    (near-identical wordings of the top do not count as competition)."""
    top = float(getattr(candidates[0], attr))
    rest = [float(getattr(c, attr)) for c, g in zip(candidates, group, strict=True) if not g][1:]
    return top - max(rest) if rest else top


def features(candidates: list[Candidate], similar_min: float | None = None) -> dict[str, float]:
    """Retrieval features of the top candidate, relative to the others."""
    if not candidates:
        return dict.fromkeys(FEATURES, 0.0)
    group = grouped(candidates, similar_min)
    top = candidates[0]
    agree = sum(1 for name in ("dense", "sparse", "lexical") if top.ranks.get(name) == 1)
    others = [c for c, g in zip(candidates[1:], group[1:], strict=True) if not g]
    ties = sum(1 for c in others if c.lexical >= top.lexical - 0.02)
    similar = sum(group)
    return {
        "dense": top.dense,
        "sparse": top.sparse,
        "lexical": top.lexical,
        "dense_margin": _gap(candidates, "dense", group),
        "sparse_margin": _gap(candidates, "sparse", group),
        "lexical_margin": _gap(candidates, "lexical", group),
        "agree": agree / 3.0,
        "lexical_ties": math.log1p(ties),
        "rrf_margin": 100.0 * _gap(candidates, "rrf", group),
        "similar": math.log1p(similar),
        "explained": top.explained,
    }


def explained_share(message_words: list[str], hadith_words: set[str]) -> float:
    """Share of the (normalized) message words that occur in the hadith's own texts
    (any of its texts: full Arabic text with its chain, and its published translations)."""
    if not message_words:
        return 0.0
    return sum(1 for w in message_words if w in hadith_words) / len(message_words)


def probability(feats: dict[str, float], model: dict[str, float]) -> float:
    z = model.get("bias", 0.0) + sum(model.get(k, 0.0) * v for k, v in feats.items())
    z = max(-50.0, min(50.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def best_wording(
    candidates: list[Candidate], group: list[bool]
) -> tuple[Candidate, list[Candidate]]:
    """The top group's best-matching wording (highest lexical similarity to the message,
    ties broken by fused rank) and the group's other wordings, in fused-rank order."""
    members = [candidates[0], *(c for c, g in zip(candidates, group, strict=True) if g)]
    i_best = max(range(len(members)), key=lambda i: (members[i].lexical, -i))
    return members[i_best], members[:i_best] + members[i_best + 1 :]


def decide(candidates: list[Candidate], th: Thresholds) -> Decision:
    """Decide on candidates already ordered by fused rank (best first)."""
    if not candidates:
        return Decision(Status.NOT_FOUND, [])
    if th.model is not None:
        group = grouped(candidates, th.similar_min)
        p = probability(features(candidates, th.similar_min), th.model)
        if p < th.closest_prob:
            return Decision(Status.NOT_FOUND, [], p)
        best, similar = best_wording(candidates, group)
        if p >= th.found_prob:
            return Decision(Status.FOUND, [best], p, similar)
        others = [c for c, g in zip(candidates[1:], group[1:], strict=True) if not g]
        return Decision(Status.CLOSEST, [best, *others][: th.max_closest], p, similar)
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
