"""Hybrid retrieval against PostgreSQL with a deterministic fake encoder.

The real bge-m3 model is not needed here: these tests check the SQL (HNSW dense and
sparse search, trigram search), cluster fusion, exclusion and the decision pipeline.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from itertools import chain
from pathlib import Path

import numpy as np
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text

from hadith_check.core.decision import Status, Thresholds
from hadith_check.index.shards import write_shard
from hadith_check.index.store import import_shards
from hadith_check.index.units import iter_units
from hadith_check.ingest.load import link_clusters, load_hadiths
from hadith_check.search.pipeline import check
from hadith_check.search.retriever import HybridRetriever
from hadith_check.sources import hadeethenc, hadith_api
from tests.sources.test_hadeethenc import fixture_manifest as he_manifest
from tests.sources.test_hadith_api import fixture_manifest as ha_manifest

ROOT = Path(__file__).resolve().parents[2]
MODEL = "fake@test"
pytestmark = pytest.mark.db


@dataclass
class _Enc:
    dense: np.ndarray
    sparse: list[dict[int, float]]


def _h(word: str) -> int:
    return int(hashlib.sha256(word.encode()).hexdigest()[:8], 16)


class FakeEncoder:
    """Bag of hashed words: similar word sets give similar vectors."""

    def encode(self, texts: list[str], batch_size: int = 16) -> _Enc:
        dense = np.zeros((len(texts), 1024), dtype=np.float32)
        sparse: list[dict[int, float]] = []
        for i, t in enumerate(texts):
            sw: dict[int, float] = {}
            for w in t.split():
                dense[i, _h(w) % 1024] += 1.0
                sw[_h(w) % 250002] = 1.0
            n = np.linalg.norm(dense[i])
            if n:
                dense[i] /= n
            sparse.append(sw)
        return _Enc(dense, sparse)


@pytest.fixture(scope="module")
def engine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL not set")
    eng = create_engine(url)
    cfg = Config(str(ROOT / "alembic.ini"))
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
    fx = ROOT / "tests" / "fixtures"
    when = date(2026, 12, 19)

    def records() -> Iterator[object]:
        return chain(
            hadith_api.iter_hadiths(ha_manifest(fx), fx, when),
            hadeethenc.iter_hadiths(he_manifest(fx), fx, when),
        )

    load_hadiths(eng, records())  # type: ignore[arg-type]
    link_clusters(eng)
    units = sorted(iter_units(records()), key=lambda u: u.uid)  # type: ignore[arg-type]
    e = FakeEncoder().encode([u.text for u in units])
    shard_dir = tmp_path_factory.mktemp("shards")
    write_shard(shard_dir / "shard-00000.npz", [u.uid for u in units], e.dense, e.sparse)
    assert import_shards(eng, shard_dir, MODEL) == len(units)
    yield eng
    eng.dispose()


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
    assert {"ix_text_chunks_dense_hnsw", "ix_text_chunks_sparse_hnsw"} <= names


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
