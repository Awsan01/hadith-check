"""Evaluation metrics, reported overall, by match type and by language.

Units: an *item* is one input message; it may produce several *segments*. Ranked lists
and gold labels are compared at cluster level (identical matn across collections), so
retrieving Muslim's copy of a hadith whose gold label is Bukhari counts as correct.

- Recall@k: share of an item's gold clusters found in the top k (merged over segments).
- MRR: reciprocal rank of the first gold cluster (positives only).
- FOUND precision: share of FOUND segments whose answer contains a gold cluster: the
  best-matching wording shown, or a near-identical wording listed with it as "similar
  wording also in" (policy Q9). "strict": the best-matching wording itself is gold.
- Coverage: share of positive items with at least one FOUND segment.
- CLOSEST rate: share of positive items with no FOUND but at least one CLOSEST.
- NOT_FOUND accuracy: share of negative items whose segments are all NOT_FOUND.
- Negatives FOUND / CLOSEST: share of negative items with a FOUND segment (the
  not-in-corpus safety gate), and with CLOSEST but no FOUND; ``*_upper95`` is the
  Wilson 95% upper confidence bound of the FOUND share.
- Latency p50/p95 per item, in milliseconds.
- "lenient" variants also accept near-duplicates of the gold hadith: another cluster
  whose Arabic matn contains the gold matn almost word for word (the same hadith through
  another chain or collection). Gates use the strict numbers.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

__all__ = ["ItemOutcome", "SegmentOutcome", "summarize", "summarize_groups", "wilson_upper"]

KS = (1, 5, 10)


@dataclass(slots=True)
class SegmentOutcome:
    status: str  # FOUND / CLOSEST / NOT_FOUND
    ranked_clusters: list[int]  # best first
    decided_clusters: list[int]  # FOUND: [match]; CLOSEST: shown candidates
    similar_clusters: list[int] = field(default_factory=list)  # Q9 group of decided[0]


@dataclass(slots=True)
class ItemOutcome:
    item_id: str
    match_type: str
    lang: str
    negative: bool
    gold_clusters: set[int]
    segments: list[SegmentOutcome] = field(default_factory=list)
    latency_ms: float = 0.0
    equivalent_clusters: set[int] = field(default_factory=set)  # near-duplicates of gold
    # one set per gold hadith: its cluster plus its near-duplicates (lenient recall)
    gold_alternatives: list[set[int]] = field(default_factory=list)

    def merged_ranking(self) -> list[int]:
        """Round-robin merge of the segments' rankings, without duplicates."""
        out: list[int] = []
        seen: set[int] = set()
        depth = max((len(s.ranked_clusters) for s in self.segments), default=0)
        for i in range(depth):
            for s in self.segments:
                if i < len(s.ranked_clusters) and s.ranked_clusters[i] not in seen:
                    seen.add(s.ranked_clusters[i])
                    out.append(s.ranked_clusters[i])
        return out


def _recall_at(o: ItemOutcome, k: int) -> float:
    if not o.gold_clusters:
        return 0.0
    if len(o.segments) <= 1:
        top = set(o.segments[0].ranked_clusters[:k]) if o.segments else set()
    else:
        top = {c for s in o.segments for c in s.ranked_clusters[:k]}
    return len(top & o.gold_clusters) / len(o.gold_clusters)


def _rr(o: ItemOutcome) -> float:
    for rank, c in enumerate(o.merged_ranking(), start=1):
        if c in o.gold_clusters:
            return 1.0 / rank
    return 0.0


def wilson_upper(k: int, n: int, z: float = 1.96) -> float | None:
    """Upper bound of the Wilson score interval for a proportion k/n."""
    if n == 0:
        return None
    p = k / n
    centre = p + z * z / (2 * n)
    spread = z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return float((centre + spread) / (1 + z * z / n))


def _answer(s: SegmentOutcome) -> set[int]:
    """Clusters a FOUND answer shows: the best-matching wording and its Q9 group."""
    return {s.decided_clusters[0], *s.similar_clusters} if s.decided_clusters else set()


def summarize(outcomes: list[ItemOutcome]) -> dict[str, float | int | None]:
    pos = [o for o in outcomes if not o.negative]
    neg = [o for o in outcomes if o.negative]
    found_segs = [
        (o, s) for o in outcomes for s in o.segments if s.status == "FOUND" and s.decided_clusters
    ]
    found = [bool(_answer(s) & o.gold_clusters) for o, s in found_segs]
    found_strict = [s.decided_clusters[0] in o.gold_clusters for o, s in found_segs]
    found_lenient = [
        bool(_answer(s) & (o.gold_clusters | o.equivalent_clusters)) for o, s in found_segs
    ]
    lat = np.array([o.latency_ms for o in outcomes]) if outcomes else np.array([0.0])

    def mean(xs: list[float]) -> float | None:
        return float(np.mean(xs)) if xs else None

    def any_status(o: ItemOutcome, st: str) -> bool:
        return any(s.status == st for s in o.segments)

    res: dict[str, float | int | None] = {
        "items": len(outcomes),
        "positives": len(pos),
        "negatives": len(neg),
    }
    for k in KS:
        res[f"recall@{k}"] = mean([_recall_at(o, k) for o in pos])
    res["mrr"] = mean([_rr(o) for o in pos])
    res["found_segments"] = len(found)
    res["found_precision"] = mean([float(x) for x in found])
    res["found_precision_strict"] = mean([float(x) for x in found_strict])
    res["found_precision_lenient"] = mean([float(x) for x in found_lenient])
    res["found_with_similar"] = sum(1 for _, s in found_segs if s.similar_clusters)

    def lenient_recall5(o: ItemOutcome) -> float:
        alts = o.gold_alternatives or [{g} for g in o.gold_clusters]
        if not alts:
            return 0.0
        top = {c for s in o.segments for c in s.ranked_clusters[:5]}
        return sum(1.0 for a in alts if a & top) / len(alts)

    res["recall@5_lenient"] = mean([lenient_recall5(o) for o in pos])
    res["coverage"] = mean([float(any_status(o, "FOUND")) for o in pos])
    res["closest_rate"] = mean(
        [float(not any_status(o, "FOUND") and any_status(o, "CLOSEST")) for o in pos]
    )
    res["closest_has_gold"] = mean(
        [
            float(
                any(
                    c in o.gold_clusters
                    for s in o.segments
                    for c in (*s.decided_clusters, *s.similar_clusters)
                )
            )
            for o in pos
            if not any_status(o, "FOUND") and any_status(o, "CLOSEST")
        ]
    )
    res["not_found_accuracy"] = mean(
        [float(all(s.status == "NOT_FOUND" for s in o.segments)) for o in neg]
    )
    neg_found = sum(1 for o in neg if any_status(o, "FOUND"))
    neg_closest = sum(1 for o in neg if not any_status(o, "FOUND") and any_status(o, "CLOSEST"))
    res["negatives_found"] = neg_found
    res["negatives_closest"] = neg_closest
    res["false_found_on_negatives"] = neg_found / len(neg) if neg else None
    res["false_found_upper95"] = wilson_upper(neg_found, len(neg))
    res["negatives_closest_rate"] = neg_closest / len(neg) if neg else None
    res["latency_p50_ms"] = float(np.percentile(lat, 50))
    res["latency_p95_ms"] = float(np.percentile(lat, 95))
    return res


def summarize_groups(
    outcomes: list[ItemOutcome],
) -> dict[str, dict[str, dict[str, float | int | None]]]:
    by_type: dict[str, list[ItemOutcome]] = defaultdict(list)
    by_lang: dict[str, list[ItemOutcome]] = defaultdict(list)
    for o in outcomes:
        by_type[o.match_type].append(o)
        by_lang[o.lang].append(o)
    return {
        "match_type": {k: summarize(v) for k, v in sorted(by_type.items())},
        "lang": {k: summarize(v) for k, v in sorted(by_lang.items())},
    }
