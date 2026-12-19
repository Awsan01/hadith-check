"""The check pipeline: segment a message, retrieve, decide. No text is generated."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from importlib import resources

from hadith_check.core.decision import Decision, Thresholds, decide
from hadith_check.core.segment import segment
from hadith_check.search.retriever import HybridRetriever, SearchResult

__all__ = ["SegmentResult", "check", "default_thresholds"]


@dataclass(frozen=True, slots=True)
class SegmentResult:
    segment: str
    decision: Decision
    search: SearchResult


def default_thresholds() -> Thresholds:
    """Thresholds calibrated on the dev set (committed with each evaluation report)."""
    path = resources.files("hadith_check.search") / "thresholds.json"
    if not path.is_file():
        return Thresholds()
    with resources.as_file(path) as p:
        return Thresholds.load(p)


def check(
    retriever: HybridRetriever,
    message: str,
    thresholds: Thresholds,
    exclude_clusters: Collection[int] = (),
) -> list[SegmentResult]:
    results = []
    for seg in segment(message):
        res = retriever.search(seg, exclude_clusters=exclude_clusters)
        results.append(SegmentResult(seg, decide(res.candidates, thresholds), res))
    return results
