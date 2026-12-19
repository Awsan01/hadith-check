"""Resumable, checksum-verified downloads into data/raw/<source>/."""

from __future__ import annotations

import hashlib
import logging
import os
import urllib.request
from collections.abc import Callable
from pathlib import Path

from hadith_check.ingest.manifest import Manifest, ManifestFile

__all__ = ["ChecksumError", "download_manifest", "sha256_file"]

log = logging.getLogger(__name__)
_CHUNK = 1 << 16
_TIMEOUT = 120
_USER_AGENT = "hadith-check-ingest/0.1 (+https://github.com/Awsan01/hadith-check)"


class ChecksumError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def _fetch(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})  # noqa: S310
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp, tmp.open("wb") as out:  # noqa: S310
        for chunk in iter(lambda: resp.read(_CHUNK), b""):
            out.write(chunk)
    os.replace(tmp, dest)


def download_manifest(
    manifest: Manifest,
    raw_dir: Path,
    *,
    fetch: Callable[[str, Path], None] = _fetch,
    progress: Callable[[int, int, ManifestFile, str], None] | None = None,
) -> list[Path]:
    """Download every file in ``manifest``; skip files already present and valid.

    Raises ``ChecksumError`` if a downloaded file does not match its pinned SHA-256
    (the bad file is removed so that a re-run starts clean).
    """
    base = raw_dir / manifest.source
    paths: list[Path] = []
    total = len(manifest.files)
    for i, f in enumerate(manifest.files, start=1):
        if not manifest.url(f).startswith("https://"):
            raise ValueError(f"refusing non-HTTPS URL for {f.path}")
        dest = base / f.path
        dest.parent.mkdir(parents=True, exist_ok=True)
        status = "cached"
        if not (dest.exists() and sha256_file(dest) == f.sha256):
            fetch(manifest.url(f), dest)
            status = "downloaded"
            got = sha256_file(dest)
            if got != f.sha256:
                dest.unlink(missing_ok=True)
                raise ChecksumError(f"{f.path}: expected {f.sha256}, got {got}")
        if progress:
            progress(i, total, f, status)
        paths.append(dest)
    return paths
