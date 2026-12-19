"""Shared integration fixtures: a test database with the fixture corpus indexed by a
deterministic fake encoder (no model download needed)."""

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
from sqlalchemy import Engine, create_engine

from hadith_check.index.shards import write_shard
from hadith_check.index.store import import_shards
from hadith_check.index.units import iter_units
from hadith_check.ingest.load import link_clusters, load_hadiths
from hadith_check.sources import hadeethenc, hadith_api
from tests.sources.test_hadeethenc import fixture_manifest as he_manifest
from tests.sources.test_hadith_api import fixture_manifest as ha_manifest

ROOT = Path(__file__).resolve().parents[2]
MODEL = "fake@test"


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
def indexed_engine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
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
