"""Calibrated decision: FOUND, CLOSEST or NOT_FOUND for one message segment.

Candidates are clusters of hadiths (identical normalized matn across collections), so
the same text in Bukhari and Muslim is one candidate, not two competing ones.
Thresholds are calibrated on the dev set (``hadith_check.evaluation.calibrate``) to
keep FOUND precision at or above the target.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path

__all__ = ["Candidate", "Decision", "Status", "Thresholds", "decide", "margin"]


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


@dataclass(frozen=True, slots=True)
class Thresholds:
    found_lexical: float = 0.80
    found_dense: float = 0.85
    found_margin: float = 0.05
    closest_dense: float = 0.70
    closest_lexical: float = 0.50
    max_closest: int = 3

    @classmethod
    def load(cls, path: Path) -> Thresholds:
        data = json.loads(path.read_text(encoding="utf-8"))
        fields = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        return cls(**fields)

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Decision:
    status: Status
    candidates: list[Candidate]  # FOUND: the match; CLOSEST: up to max_closest; else []


def margin(candidates: list[Candidate]) -> float:
    """Dense-score gap between the top candidate and the best other candidate."""
    if not candidates:
        return 0.0
    if len(candidates) == 1:
        return candidates[0].dense
    best_other = max(c.dense for c in candidates[1:])
    return candidates[0].dense - best_other


def decide(candidates: list[Candidate], th: Thresholds) -> Decision:
    """Decide on candidates already ordered by fused rank (best first)."""
    if not candidates:
        return Decision(Status.NOT_FOUND, [])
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
