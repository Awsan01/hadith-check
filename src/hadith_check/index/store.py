"""Import index shards into PostgreSQL (text_chunks)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
from sqlalchemy import Engine, text

from hadith_check.embed.constants import VOCAB_SIZE
from hadith_check.index.shards import read_shard, shard_paths
from hadith_check.index.units import parse_unit_id

__all__ = ["format_dense", "format_sparse", "import_shards"]

_HNSW = {
    "ix_text_chunks_dense_hnsw": (
        "CREATE INDEX ix_text_chunks_dense_hnsw ON text_chunks "
        "USING hnsw (dense vector_cosine_ops) WITH (m = 16, ef_construction = 64)"
    ),
    "ix_text_chunks_sparse_hnsw": (
        "CREATE INDEX ix_text_chunks_sparse_hnsw ON text_chunks "
        "USING hnsw (sparse sparsevec_ip_ops) WITH (m = 16, ef_construction = 64)"
    ),
}


def format_dense(v: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.6g}" for x in v.tolist()) + "]"


def format_sparse(weights: dict[int, float], dim: int = VOCAB_SIZE) -> str:
    """pgvector sparsevec text format; its indices are 1-based."""
    body = ",".join(f"{k + 1}:{w:.6g}" for k, w in sorted(weights.items()) if w > 0)
    return "{" + body + "}/" + str(dim)


def import_shards(
    engine: Engine,
    directory: Path,
    model: str,
    progress: Callable[[int, int, int], None] | None = None,
) -> int:
    """Replace all chunks of ``model`` with the shards in ``directory``.

    Returns the number of rows imported. Unit ids that do not match a stored text are
    an error: the index must be built from the same corpus as the database.
    """
    paths = list(shard_paths(directory))
    with engine.begin() as conn:
        ids = {
            (k, e): i
            for k, e, i in conn.execute(
                text(
                    "SELECT h.key, t.edition, t.id FROM hadith_texts t "
                    "JOIN hadiths h ON h.id = t.hadith_id"
                )
            )
        }
        conn.execute(text("SET LOCAL maintenance_work_mem = '1GB'"))
        for name in _HNSW:
            conn.execute(text(f"DROP INDEX IF EXISTS {name}"))
        conn.execute(text("DELETE FROM text_chunks WHERE model = :m"), {"m": model})

        raw = conn.connection.dbapi_connection
        if raw is None:
            raise RuntimeError("no DBAPI connection")
        total = 0
        with raw.cursor() as cur:  # type: ignore[attr-defined]
            for n, path in enumerate(paths, start=1):
                shard = read_shard(path)
                with cur.copy(
                    "COPY text_chunks (text_id, chunk_no, model, dense, sparse) FROM STDIN"
                ) as cp:
                    for uid, dense, sparse in zip(
                        shard.uids, shard.dense, shard.sparse, strict=True
                    ):
                        key, edition, chunk_no = parse_unit_id(uid)
                        tid = ids.get((key, edition))
                        if tid is None:
                            raise ValueError(f"unit {uid} has no matching text in the DB")
                        cp.write_row(
                            (tid, chunk_no, model, format_dense(dense), format_sparse(sparse))
                        )
                total += len(shard.uids)
                if progress:
                    progress(n, len(paths), total)
        for ddl in _HNSW.values():
            conn.execute(text(ddl))
        conn.execute(text("ANALYZE text_chunks"))
    return total
