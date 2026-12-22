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
from sqlalchemy.exc import DBAPIError

from hadith_check.core.decision import Candidate, explained_share
from hadith_check.core.fusion import rrf
from hadith_check.core.normalize import normalize
from hadith_check.core.text import detect_lang, embedding_text, is_arabic
from hadith_check.core.wording import wording_similarity
from hadith_check.index.store import format_dense, format_sparse

__all__ = ["Encoder", "HybridRetriever", "SearchResult"]

TOP_K = 50
RERANK_TOP = 10
TRGM_THRESHOLD = 0.5
TRGM_TIMEOUT_MS = 1000
EF_SEARCH = 100


class Encoder(Protocol):
    def encode(self, texts: list[str], batch_size: int = ...) -> object: ...


class Reranker(Protocol):
    def score(self, query: str, passages: list[str]) -> list[float]: ...


@dataclass(slots=True)
class SearchResult:
    candidates: list[Candidate]
    timings_ms: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _Hit:
    text_id: int
    hadith_id: int
    cluster_id: int
    score: float


_DENSE_SQL = text(
    """
    SELECT d.text_id, t.hadith_id, h.cluster_id, 1 - d.dist AS score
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
# Exact scan, no index: HNSW graphs do not work for these very sparse vectors (a query
# has ~15 non-zero terms out of 250k, so most neighbours share none), and a full scan
# of the sparse column takes ~20 ms.
_SPARSE_SQL = text(
    """
    SELECT s.text_id, t.hadith_id, h.cluster_id, -s.neg_ip AS score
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
# Trigram word similarity of the query to the texts the other two signals found.
_RESCORE_SQL = text(
    """
    SELECT t.id, t.hadith_id, h.cluster_id, word_similarity(:q, t.matn_search) AS score
    FROM hadith_texts t JOIN hadiths h ON h.id = t.hadith_id
    WHERE t.id = ANY(:ids)
    """
)
# Independent trigram retrieval (GIN index), used for Arabic queries, where it is fast
# and catches partial quotes with typos that the embeddings can miss.
_TRGM_SQL = text(
    """
    SELECT t.id, t.hadith_id, h.cluster_id, word_similarity(:q, t.matn_search) AS score
    FROM hadith_texts t
    JOIN hadiths h ON h.id = t.hadith_id
    WHERE t.role IN ('original', 'translation') AND :q <% t.matn_search
    ORDER BY score DESC
    LIMIT :k
    """
)


_RERANK_TEXT_SQL = text(
    """
    SELECT t.hadith_id, (t.lang = :lang) AS preferred, t.matn
    FROM hadith_texts t
    WHERE t.hadith_id = ANY(:ids) AND t.role IN ('original', 'translation')
      AND (t.lang = :lang OR t.role = 'original')
    ORDER BY t.hadith_id, preferred DESC, t.role
    """
)

# One normalized Arabic matn per candidate cluster (the members of a cluster share it).
_MATN_SQL = text(
    """
    SELECT DISTINCT ON (h.cluster_id) h.cluster_id, t.matn_search
    FROM hadiths h JOIN hadith_texts t ON t.hadith_id = h.id AND t.role = 'original'
    WHERE h.cluster_id = ANY(:cids)
    ORDER BY h.cluster_id, length(t.matn_search) DESC
    """
)
SIMILAR_TOP = 10  # candidates compared with the top one for near-identical wording

# Every word of a cluster's texts (full text, chain included, and translations).
_FULL_VOCAB_SQL = text(
    """
    SELECT t.search_text FROM hadith_texts t JOIN hadiths h ON h.id = t.hadith_id
    WHERE h.cluster_id = :cid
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
    return [_Hit(int(r[0]), int(r[1]), int(r[2]), float(r[3])) for r in rows]


class HybridRetriever:
    def __init__(
        self,
        engine: Engine,
        encoder: Encoder,
        model: str,
        k: int = TOP_K,
        reranker: Reranker | None = None,
        rerank_top: int = RERANK_TOP,
    ) -> None:
        self.engine = engine
        self.encoder = encoder
        self.model = model
        self.k = k
        self.reranker = reranker
        self.rerank_top = rerank_top

    def _rerank(self, query: str, candidates: list[Candidate]) -> list[Candidate]:
        """Re-order the top candidates with the cross-encoder (texts in the query's
        language when published, otherwise the Arabic matn)."""
        if self.reranker is None:
            return candidates
        head, tail = candidates[: self.rerank_top], candidates[self.rerank_top :]
        lang = detect_lang(query).value
        ids = [c.hadith_ids[0] for c in head]
        with self.engine.connect() as conn:
            rows = conn.execute(_RERANK_TEXT_SQL, {"ids": ids, "lang": lang}).all()
        best: dict[int, str] = {}
        for hid, _pref, matn in rows:  # ordered: preferred language first
            best.setdefault(int(hid), str(matn))
        passages = [best.get(c.hadith_ids[0], "") for c in head]
        scores = self.reranker.score(embedding_text(query), passages)
        for c, sc in zip(head, scores, strict=True):
            c.rerank = float(sc)
        head.sort(key=lambda c: -(c.rerank or 0.0))
        return head + tail

    def mark_similar(self, candidates: list[Candidate]) -> None:
        """Set ``similar_to_top`` on the first ``SIMILAR_TOP`` candidates: how
        near-identical their Arabic matn is to the top candidate's (core.wording). The
        decision groups them with the top one only above the calibrated cut-off."""
        head = candidates[:SIMILAR_TOP]
        if len(head) < 2:
            return
        with self.engine.connect() as conn:
            rows = conn.execute(_MATN_SQL, {"cids": [c.cluster_id for c in head]}).all()
        matn = {int(cid): str(m) for cid, m in rows}
        top = matn.get(head[0].cluster_id, "")
        for c in head[1:]:
            c.similar_to_top = wording_similarity(top, matn.get(c.cluster_id, ""))

    def explain(self, message: str, candidate: Candidate) -> None:
        """Set ``candidate.explained``: the share of the message's words found in the
        candidate's own texts (``core.decision.explained_share``)."""
        with self.engine.connect() as conn:
            rows = conn.execute(_FULL_VOCAB_SQL, {"cid": candidate.cluster_id}).scalars()
            words = {w for t in rows for w in str(t).split()}
        candidate.explained = explained_share(normalize(message).split(), words)

    def vocabulary(self, cluster_id: int) -> set[str]:
        """Normalized words of every indexed text of a cluster (all languages)."""
        with self.engine.connect() as conn:
            rows = conn.execute(_VOCAB_SQL, {"cid": cluster_id}).scalars()
            return {w for text in rows for w in text.split()}

    @staticmethod
    def _lexical(
        conn: Connection, norm: str, arabic: bool, found: list[_Hit], k: int
    ) -> list[_Hit]:
        """Trigram signal: re-score every text the embeddings found, and (for Arabic)
        add an independent trigram retrieval, bounded by a statement timeout so a slow
        query can never break the latency budget."""
        if not norm:
            return []
        hits = {
            h.text_id: h
            for h in _hits(conn, _RESCORE_SQL, {"q": norm, "ids": [h.text_id for h in found]})
        }
        if arabic:
            try:
                with conn.begin_nested():
                    conn.execute(text(f"SET LOCAL statement_timeout = {TRGM_TIMEOUT_MS}"))
                    for h in _hits(conn, _TRGM_SQL, {"q": norm, "k": k}):
                        hits.setdefault(h.text_id, h)
                    conn.execute(text("SET LOCAL statement_timeout = 0"))
            except DBAPIError:
                pass  # timed out: keep the re-scored list
        return sorted(hits.values(), key=lambda h: -h.score)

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
            lexical = self._lexical(conn, norm, is_arabic(query), dense + sparse, k)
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
        if self.reranker is not None and candidates:
            t = time.perf_counter()
            candidates = self._rerank(query, candidates)
            timings["rerank"] = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        self.mark_similar(candidates)
        if candidates:
            self.explain(query, candidates[0])
        timings["similar"] = (time.perf_counter() - t) * 1000
        timings["total"] = (time.perf_counter() - t0) * 1000
        return SearchResult(candidates, timings)
