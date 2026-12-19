"""Portable index shards: numpy .npz files with ids, dense and sparse vectors.

Format per shard:
- ``uids``: unicode array of unit ids
- ``dense``: float16 (n, 1024)
- ``sp_indptr``, ``sp_indices`` (int32 token ids), ``sp_values`` (float16): CSR rows
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np

__all__ = ["Shard", "read_shard", "shard_paths", "write_shard"]


@dataclass(frozen=True, slots=True)
class Shard:
    uids: list[str]
    dense: np.ndarray
    sparse: list[dict[int, float]]


def write_shard(
    path: Path, uids: list[str], dense: np.ndarray, sparse: list[dict[int, float]]
) -> None:
    indptr = [0]
    indices: list[int] = []
    values: list[float] = []
    for row in sparse:
        for k in sorted(row):
            indices.append(k)
            values.append(row[k])
        indptr.append(len(indices))
    tmp = path.with_name(path.name + ".tmp.npz")
    np.savez_compressed(
        tmp,
        uids=np.array(uids),
        dense=dense.astype(np.float16),
        sp_indptr=np.array(indptr, dtype=np.int64),
        sp_indices=np.array(indices, dtype=np.int32),
        sp_values=np.array(values, dtype=np.float16),
    )
    tmp.replace(path)  # atomic: a shard file is either complete or absent


def read_shard(path: Path) -> Shard:
    with np.load(path) as z:
        uids = [str(u) for u in z["uids"]]
        dense = z["dense"].astype(np.float32)
        indptr, indices, values = z["sp_indptr"], z["sp_indices"], z["sp_values"]
        sparse = [
            {int(k): float(v) for k, v in zip(indices[a:b], values[a:b], strict=True)}
            for a, b in pairwise(indptr)
        ]
    return Shard(uids, dense, sparse)


def shard_paths(directory: Path) -> Iterator[Path]:
    yield from sorted(directory.glob("shard-*.npz"))


def write_meta(directory: Path, meta: dict[str, object]) -> None:
    (directory / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


def read_meta(directory: Path) -> dict[str, object]:
    path = directory / "meta.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
