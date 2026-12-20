"""Hybrid retrieval: dense (pgvector HNSW), sparse (bge-m3 lexical weights, sparsevec)
and character trigrams (pg_trgm), fused with Reciprocal Rank Fusion at cluster level.
"""

from __future__ import annotations

import time
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np
from sqlalchemy import Connection, Engine, text

from hadith_check.core.decision import Candidate
from hadith_check.core.fusion import rrf
from hadith_check.core.normalize import normalize
from hadith_check.core.text import embedding_text
from hadith_check.index.store import format_dense, format_sparse

__all__ = ["Encoder", "HybridRetriever", "SearchResult"]

TOP_K = 50
TRGM_THRESHOLD = 0.3
EF_SEARCH = 100


class Encoder(Protocol):
    def encode(self, texts: list[str], batch_size: int = ...) -> object: ...


@dataclass(slots=True)
class SearchResult:
    candidates: list[Candidate]
    timings_ms: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _Hit:
    hadith_id: int
    cluster_id: int
    score: float


_DENSE_SQL = text(
    """
    SELECT t.hadith_id, h.cluster_id, 1 - d.dist AS score
    FROM (
        SELECT c.text_id, c.dense <=> CAST(:q AS vector) AS dist
        FROM text_chunks c
        WHERE c.model = :model
        ORDER BY c.dense <=> CAST(:q AS vector)
        LIMIT :k
    ) d
    JOIN hadith_texts t ON t.id = d.text_id
    JOIN hadiths h ON h.id = t.hadith_id
    ORDER BY d.dist
    """
)
_SPARSE_SQL = text(
    """
    SELECT t.hadith_id, h.cluster_id, -s.neg_ip AS score
    FROM (
        SELECT c.text_id, c.sparse <#> CAST(:q AS sparsevec) AS neg_ip
        FROM text_chunks c
        WHERE c.model = :model
        ORDER BY c.sparse <#> CAST(:q AS sparsevec)
        LIMIT :k
    ) s
    JOIN hadith_texts t ON t.id = s.text_id
    JOIN hadiths h ON h.id = t.hadith_id
    ORDER BY s.neg_ip
    """
)
_TRGM_SQL = text(
    """
    SELECT t.hadith_id, h.cluster_id, word_similarity(:q, t.matn_search) AS score
    FROM hadith_texts t
    JOIN hadiths h ON h.id = t.hadith_id
    WHERE t.role IN ('original', 'translation') AND :q <% t.matn_search
    ORDER BY score DESC
    LIMIT :k
    """
)


_VOCAB_SQL = text(
    """
    SELECT t.matn_search FROM hadith_texts t JOIN hadiths h ON h.id = t.hadith_id
    WHERE h.cluster_id = :cid AND t.role IN ('original', 'translation')
    """
)


def _hits(conn: Connection, sql: object, params: dict[str, object]) -> list[_Hit]:
    rows = conn.execute(sql, params)  # type: ignore[call-overload]
    return [_Hit(int(r[0]), int(r[1]), float(r[2])) for r in rows]


class HybridRetriever:
    def __init__(self, engine: Engine, encoder: Encoder, model: str, k: int = TOP_K) -> None:
        self.engine = engine
        self.encoder = encoder
        self.model = model
        self.k = k

    def vocabulary(self, cluster_id: int) -> set[str]:
        """Normalized words of every indexed text of a cluster (all languages)."""
        with self.engine.connect() as conn:
            rows = conn.execute(_VOCAB_SQL, {"cid": cluster_id}).scalars()
            return {w for text in rows for w in text.split()}

    def search(self, query: str, exclude_clusters: Collection[int] = ()) -> SearchResult:
        timings: dict[str, float] = {}
        t0 = time.perf_counter()
        enc = self.encoder.encode([embedding_text(query)], batch_size=1)
        dense_vec: np.ndarray = enc.dense[0]  # type: ignore[attr-defined]
        sparse_w: dict[int, float] = enc.sparse[0]  # type: ignore[attr-defined]
        timings["encode"] = (time.perf_counter() - t0) * 1000
        norm = normalize(query)
        # Over-fetch when clusters are excluded (evaluation of held-out hadiths).
        k = self.k + (4 * len(exclude_clusters) if exclude_clusters else 0)
        k = min(k, self.k * 4)

        with self.engine.connect() as conn:
            conn.execute(text(f"SET hnsw.ef_search = {max(EF_SEARCH, k)}"))
            conn.execute(text("SET hnsw.iterative_scan = relaxed_order"))
            conn.execute(text(f"SET pg_trgm.word_similarity_threshold = {TRGM_THRESHOLD}"))
            t = time.perf_counter()
            dense = _hits(
                conn, _DENSE_SQL, {"q": format_dense(dense_vec), "model": self.model, "k": k}
            )
            timings["dense"] = (time.perf_counter() - t) * 1000
            t = time.perf_counter()
            sparse = (
                _hits(
                    conn, _SPARSE_SQL, {"q": format_sparse(sparse_w), "model": self.model, "k": k}
                )
                if sparse_w
                else []
            )
            timings["sparse"] = (time.perf_counter() - t) * 1000
            t = time.perf_counter()
            lexical = _hits(conn, _TRGM_SQL, {"q": norm, "k": k}) if norm else []
            timings["lexical"] = (time.perf_counter() - t) * 1000

        excluded = set(exclude_clusters)
        signals = {"dense": dense, "sparse": sparse, "lexical": lexical}
        best: dict[str, dict[int, float]] = {}
        rankings: list[list[int]] = []
        members: dict[int, list[int]] = {}
        ranks: dict[int, dict[str, int]] = {}
        for name, hits in signals.items():
            order: list[int] = []
            scores: dict[int, float] = {}
            for h in hits:
                if h.cluster_id in excluded:
                    continue
                ids = members.setdefault(h.cluster_id, [])
                if h.hadith_id not in ids:
                    ids.append(h.hadith_id)
                if h.cluster_id not in scores:
                    scores[h.cluster_id] = h.score
                    order.append(h.cluster_id)
                    ranks.setdefault(h.cluster_id, {})[name] = len(order)
            best[name] = scores
            rankings.append(order[: self.k])

        candidates = [
            Candidate(
                cluster_id=cid,
                hadith_ids=members[cid],
                rrf=score,
                dense=best["dense"].get(cid, 0.0),
                sparse=best["sparse"].get(cid, 0.0),
                lexical=best["lexical"].get(cid, 0.0),
                ranks=ranks.get(cid, {}),
            )
            for cid, score in rrf(rankings)
        ]
        timings["total"] = (time.perf_counter() - t0) * 1000
        return SearchResult(candidates, timings)
