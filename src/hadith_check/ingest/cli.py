"""Command line for ingestion: ``python -m hadith_check.ingest.cli {download,load,all}``."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import UTC, datetime
from itertools import chain

from sqlalchemy import create_engine

from hadith_check.config import get_settings
from hadith_check.ingest.download import download_manifest
from hadith_check.ingest.load import link_clusters, load_hadiths
from hadith_check.ingest.manifest import ManifestFile, load_manifest
from hadith_check.sources import hadeethenc, hadith_api

SOURCES = ("hadith-api", "hadeethenc")


def _progress(i: int, n: int, f: ManifestFile, status: str) -> None:
    print(f"[{i}/{n}] {status:10} {f.path}", flush=True)


def cmd_download() -> None:
    raw = get_settings().raw_dir
    for name in SOURCES:
        download_manifest(load_manifest(name), raw, progress=_progress)


def cmd_load() -> None:
    settings = get_settings()
    engine = create_engine(settings.sqlalchemy_url())
    # The pinned files are immutable, so the retrieval date is the date of this load.
    retrieved = datetime.now(UTC).date()
    records = chain(
        hadith_api.iter_hadiths(load_manifest("hadith-api"), settings.raw_dir, retrieved),
        hadeethenc.iter_hadiths(load_manifest("hadeethenc"), settings.raw_dir, retrieved),
    )
    total = load_hadiths(
        engine,
        records,
        progress=lambda slug, s: print(
            f"loaded {slug:10} hadiths={s.hadiths} texts={s.texts} grades={s.grades}", flush=True
        ),
    )
    linked = link_clusters(engine)
    print(
        f"done: collections={total.collections} hadiths={total.hadiths} "
        f"texts={total.texts} grades={total.grades} linked={linked}"
    )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
    p = argparse.ArgumentParser(prog="hadith-check-ingest")
    p.add_argument("command", choices=["download", "load", "all"])
    args = p.parse_args(argv)
    if args.command in ("download", "all"):
        cmd_download()
    if args.command in ("load", "all"):
        cmd_load()
    return 0


if __name__ == "__main__":
    sys.exit(main())
