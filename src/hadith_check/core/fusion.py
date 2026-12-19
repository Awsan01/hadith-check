"""Reciprocal Rank Fusion (Cormack, Clarke and Buettcher, SIGIR 2009)."""

from __future__ import annotations

from collections.abc import Hashable, Sequence

__all__ = ["RRF_K", "rrf"]

RRF_K = 60


def rrf[T: Hashable](rankings: Sequence[Sequence[T]], k: int = RRF_K) -> list[tuple[T, float]]:
    """Fuse ranked lists: score(d) = sum over lists of 1 / (k + rank), rank from 1.

    Items appearing twice in one list count once (their best rank). Ties are broken by
    first appearance, so the result is deterministic.
    """
    scores: dict[T, float] = {}
    order: dict[T, int] = {}
    for ranking in rankings:
        seen: set[T] = set()
        for rank, item in enumerate(ranking, start=1):
            if item in seen:
                continue
            seen.add(item)
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
            order.setdefault(item, len(order))
    return sorted(scores.items(), key=lambda kv: (-kv[1], order[kv[0]]))
