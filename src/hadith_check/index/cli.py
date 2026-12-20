"""Index build: ``python -m hadith_check.index.cli {encode,import,all,fetch}``.

encode  embed every unit into shards under data/index/<model tag>/ (resumable: finished
        shards are skipped; the corpus fingerprint must match the one being resumed)
import  load the shards into PostgreSQL (text_chunks) and rebuild the HNSW indexes
fetch   download a prebuilt index tarball (e.g. a GitHub Release asset built on Kaggle),
        verify its SHA-256 and unpack it under data/index/
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, datetime
from itertools import chain
from pathlib import Path

from sqlalchemy import create_engine

from hadith_check.config import get_settings
from hadith_check.embed.constants import MODEL_ID, MODEL_REVISION, MODEL_TAG
from hadith_check.ingest.manifest import load_manifest
from hadith_check.sources import hadeethenc, hadith_api

from .shards import read_meta, write_meta, write_shard
from .store import import_shards
from .units import Unit, corpus_fingerprint, iter_units

SHARD_SIZE = 2048


def index_dir(data_dir: Path) -> Path:
    return data_dir / "index" / MODEL_TAG.replace("/", "_").replace("@", "-")


def load_units(raw_dir: Path) -> list[Unit]:
    when = datetime.now(UTC).date()
    records = chain(
        hadith_api.iter_hadiths(load_manifest("hadith-api"), raw_dir, when),
        hadeethenc.iter_hadiths(load_manifest("hadeethenc"), raw_dir, when),
    )
    return sorted(iter_units(records), key=lambda u: u.uid)


def cmd_encode(args: argparse.Namespace) -> None:
    from hadith_check.embed.bge_m3 import BgeM3Encoder  # heavy import, only when encoding

    settings = get_settings()
    out = Path(args.out) if args.out else index_dir(settings.data_dir)
    out.mkdir(parents=True, exist_ok=True)
    units = load_units(settings.raw_dir)
    fp = corpus_fingerprint(units)
    meta = read_meta(out)
    if meta and meta.get("corpus_fingerprint") != fp:
        sys.exit(f"{out} holds shards of a different corpus; remove it to rebuild")
    write_meta(
        out,
        {
            "model": MODEL_ID,
            "revision": MODEL_REVISION,
            "units": len(units),
            "shard_size": SHARD_SIZE,
            "corpus_fingerprint": fp,
            "max_length": args.max_length,
        },
    )
    n_shards = (len(units) + SHARD_SIZE - 1) // SHARD_SIZE
    # --part K --parts N: this process encodes only the shards i with i % N == K, so
    # N machines (e.g. CI jobs) can build the index in parallel and merge the files.
    todo = [
        i
        for i in range(n_shards)
        if i % args.parts == args.part and not (out / f"shard-{i:05d}.npz").exists()
    ]
    print(f"{len(units)} units in {n_shards} shards; {len(todo)} to encode", flush=True)
    if not todo:
        return
    enc = BgeM3Encoder(
        max_length=args.max_length, threads=args.threads, device=args.device, bf16=args.bf16
    )
    started = time.time()
    done_units = 0
    for k, i in enumerate(todo, start=1):
        part = units[i * SHARD_SIZE : (i + 1) * SHARD_SIZE]
        e = enc.encode([u.text for u in part], batch_size=args.batch_size)
        write_shard(out / f"shard-{i:05d}.npz", [u.uid for u in part], e.dense, e.sparse)
        done_units += len(part)
        rate = done_units / (time.time() - started)
        left = sum(len(units[j * SHARD_SIZE : (j + 1) * SHARD_SIZE]) for j in todo[k:])
        eta = left / rate / 60
        print(
            f"[{k}/{len(todo)}] shard {i:05d}: {rate:.1f} units/s, ~{eta:.0f} min left", flush=True
        )


def cmd_import(args: argparse.Namespace) -> None:
    settings = get_settings()
    src = Path(args.out) if args.out else index_dir(settings.data_dir)
    engine = create_engine(settings.sqlalchemy_url())
    n = import_shards(
        engine,
        src,
        MODEL_TAG,
        progress=lambda i, t, rows: print(f"[{i}/{t}] {rows} rows", flush=True),
    )
    print(f"imported {n} chunks for {MODEL_TAG}")


def cmd_fetch(args: argparse.Namespace) -> None:
    import tarfile
    import tempfile

    from hadith_check.ingest.download import _fetch, sha256_file

    if not args.url or not args.sha256:
        sys.exit("fetch needs --url and --sha256")
    if not args.url.startswith("https://"):
        sys.exit("refusing a non-HTTPS URL")
    dest_root = get_settings().data_dir / "index"
    dest_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest_root) as tmp:
        tar_path = Path(tmp) / "index.tar"
        print(f"downloading {args.url}", flush=True)
        _fetch(args.url, tar_path)
        got = sha256_file(tar_path)
        if got != args.sha256.lower():
            sys.exit(f"checksum mismatch: expected {args.sha256}, got {got}")
        with tarfile.open(tar_path) as tar:
            tar.extractall(dest_root, filter="data")  # rejects absolute paths and links out
    expected = index_dir(get_settings().data_dir)
    print(f"unpacked into {dest_root}; import reads {expected}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="hadith-check-index")
    p.add_argument("command", choices=["encode", "import", "all", "fetch"])
    p.add_argument("--url", help="fetch: HTTPS URL of the index tarball")
    p.add_argument("--sha256", help="fetch: expected SHA-256 of the tarball")
    p.add_argument("--out", help="shard directory (default: data/index/<model>)")
    p.add_argument("--device", default="cpu", help="cpu or cuda")
    p.add_argument("--bf16", action="store_true", help="bfloat16 autocast (faster)")
    p.add_argument("--threads", type=int, default=None)
    p.add_argument("--batch-size", type=int, default=16)
    p.add_argument("--max-length", type=int, default=512)
    p.add_argument("--part", type=int, default=0, help="encode only shards i %% parts == part")
    p.add_argument("--parts", type=int, default=1)
    args = p.parse_args(argv)
    if args.command in ("encode", "all"):
        cmd_encode(args)
    if args.command in ("import", "all"):
        cmd_import(args)
    if args.command == "fetch":
        cmd_fetch(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
