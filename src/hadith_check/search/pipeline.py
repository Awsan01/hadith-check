"""The check pipeline: segment a message, retrieve, decide. No text is generated."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from importlib import resources

from hadith_check.core.decision import Decision, Thresholds, decide
from hadith_check.core.normalize import normalize
from hadith_check.core.segment import MAX_SEGMENTS, segment
from hadith_check.core.split import find_split
from hadith_check.search.retriever import HybridRetriever, SearchResult

__all__ = ["SegmentResult", "check", "default_thresholds", "search_segments"]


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


def search_segments(
    retriever: HybridRetriever,
    message: str,
    exclude_clusters: Collection[int] = (),
    split_merged: bool = False,
    max_segments: int = MAX_SEGMENTS,
) -> list[tuple[str, SearchResult]]:
    """Segment and search a message.

    With ``split_merged``, a segment whose words are only partly explained by its best
    match is cut where that match stops (see ``core.split``) and each part is searched
    on its own: this separates several hadiths pasted into one paragraph.
    """
    out: list[tuple[str, SearchResult]] = []

    def handle(seg: str, budget: int) -> None:
        res = retriever.search(seg, exclude_clusters=exclude_clusters)
        if split_merged and budget > 1 and res.candidates:
            vocab = retriever.vocabulary(res.candidates[0].cluster_id)
            sp = find_split(normalize(seg).split(), vocab)
            if sp is not None:
                matched, rest = " ".join(sp.matched), " ".join(sp.rest)
                if sp.rest_first:
                    handle(rest, budget - 1)
                    out.append((matched, retriever.search(matched, exclude_clusters)))
                else:
                    out.append((matched, retriever.search(matched, exclude_clusters)))
                    handle(rest, budget - 1)
                return
        out.append((seg, res))

    for seg in segment(message):
        remaining = max_segments - len(out)
        if remaining <= 0:
            break
        handle(seg, remaining)
    return out[:max_segments]


def check(
    retriever: HybridRetriever,
    message: str,
    thresholds: Thresholds,
    exclude_clusters: Collection[int] = (),
    split_merged: bool = False,
) -> list[SegmentResult]:
    return [
        SegmentResult(seg, decide(res.candidates, thresholds), res)
        for seg, res in search_segments(retriever, message, exclude_clusters, split_merged)
    ]
