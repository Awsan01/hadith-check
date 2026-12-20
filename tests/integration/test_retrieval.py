"""Hybrid retrieval against PostgreSQL with a deterministic fake encoder.

The real bge-m3 model is not needed here: these tests check the SQL (HNSW dense and
sparse search, trigram search), cluster fusion, exclusion and the decision pipeline.
"""

from __future__ import annotations

import pytest
from sqlalchemy import Engine, text

from hadith_check.core.decision import Status, Thresholds
from hadith_check.search.pipeline import check
from hadith_check.search.retriever import HybridRetriever
from tests.integration.conftest import MODEL, FakeEncoder

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def engine(indexed_engine: Engine) -> Engine:
    return indexed_engine


def _cluster(engine: Engine, key: str) -> int:
    with engine.connect() as c:
        return int(
            c.execute(
                text("SELECT cluster_id FROM hadiths WHERE key = :k"), {"k": key}
            ).scalar_one()
        )


def test_hnsw_indexes_rebuilt_after_import(engine: Engine) -> None:
    with engine.connect() as c:
        names = set(
            c.execute(
                text("SELECT indexname FROM pg_indexes WHERE tablename = 'text_chunks'")
            ).scalars()
        )
    assert "ix_text_chunks_dense_hnsw" in names
    assert "ix_text_chunks_sparse_hnsw" not in names  # exact scan, see migration 0004


def test_exact_arabic_query_ranks_gold_first(engine: Engine) -> None:
    r = HybridRetriever(engine, FakeEncoder(), MODEL)
    res = r.search("إنما الأعمال بالنيات وإنما لكل امرئ ما نوى فمن كانت هجرته إلى دنيا يصيبها")
    top = res.candidates[0]
    assert top.cluster_id == _cluster(engine, "hadith-api:bukhari:1")
    assert top.lexical > 0.8
    assert top.dense > 0.5
    assert set(res.timings_ms) >= {"encode", "dense", "sparse", "lexical", "total"}


def test_translation_query_finds_hadith(engine: Engine) -> None:
    r = HybridRetriever(engine, FakeEncoder(), MODEL)
    res = r.search("When the Prophet felt the need of relieving himself, he went far off")
    assert res.candidates[0].cluster_id == _cluster(engine, "hadith-api:abudawud:2")


def test_excluded_cluster_is_never_returned(engine: Engine) -> None:
    r = HybridRetriever(engine, FakeEncoder(), MODEL)
    cid = _cluster(engine, "hadith-api:bukhari:1")
    res = r.search("إنما الأعمال بالنيات وإنما لكل امرئ ما نوى", exclude_clusters={cid})
    assert cid not in {c.cluster_id for c in res.candidates}


def test_pipeline_found_and_not_found(engine: Engine) -> None:
    r = HybridRetriever(engine, FakeEncoder(), MODEL)
    th = Thresholds(
        found_lexical=0.8,
        found_dense=0.99,
        found_margin=0.1,
        closest_dense=0.9,
        closest_lexical=0.7,
    )
    found = check(r, "إنما الأعمال بالنيات وإنما لكل امرئ ما نوى", th)
    assert found[0].decision.status is Status.FOUND
    none = check(r, "Please do not park in front of the warehouse gate today", th)
    assert none[0].decision.status is Status.NOT_FOUND


def test_split_separates_two_pasted_hadiths(engine: Engine) -> None:
    from hadith_check.search.pipeline import search_segments

    r = HybridRetriever(engine, FakeEncoder(), MODEL)
    a = "إنما الأعمال بالنيات وإنما لكل امرئ ما نوى فمن كانت هجرته إلى دنيا يصيبها"
    b = "كان إذا أراد البراز انطلق حتى لا يراه أحد من الناس في الطريق"
    merged = f"{a} {b}"
    plain = search_segments(r, merged, split_merged=False)
    assert len(plain) == 1
    parts = search_segments(r, merged, split_merged=True)
    assert len(parts) == 2
    tops = [res.candidates[0].cluster_id for _, res in parts]
    assert tops == [
        _cluster(engine, "hadith-api:bukhari:1"),
        _cluster(engine, "hadith-api:abudawud:2"),
    ]
    # A single hadith is never split.
    assert len(search_segments(r, a, split_merged=True)) == 1


class ReverseReranker:
    """Scores passages so that the fused order is reversed (to test the plumbing)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    def score(self, query: str, passages: list[str]) -> list[float]:
        self.calls.append((query, len(passages)))
        return [i / max(1, len(passages)) for i in range(len(passages))]


def test_reranker_reorders_top_candidates(engine: Engine) -> None:
    base = HybridRetriever(engine, FakeEncoder(), MODEL)
    q = "كان إذا أراد البراز انطلق حتى لا يراه أحد"
    plain = [c.cluster_id for c in base.search(q).candidates]
    rr = ReverseReranker()
    reranked = HybridRetriever(engine, FakeEncoder(), MODEL, reranker=rr, rerank_top=10)
    res = reranked.search(q)
    head = min(10, len(plain))
    assert [c.cluster_id for c in res.candidates][:head] == list(reversed(plain[:head]))
    assert all(c.rerank is not None for c in res.candidates[:head])
    assert rr.calls[0][1] == head
    assert "rerank" in res.timings_ms
