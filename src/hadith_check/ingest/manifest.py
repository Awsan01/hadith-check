"""Pinned download manifests.

A manifest lists every upstream file with its exact URL and SHA-256. Manifests are
committed; the data they point to is not.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

__all__ = ["Manifest", "ManifestFile", "load_manifest"]


@dataclass(frozen=True, slots=True)
class ManifestFile:
    path: str  # relative path inside the source, also used under data/raw/<source>/
    sha256: str
    size: int


@dataclass(frozen=True, slots=True)
class Manifest:
    source: str
    version: str
    license: str
    homepage: str
    base_url: str  # file URL = base_url + path
    files: tuple[ManifestFile, ...]

    def url(self, f: ManifestFile) -> str:
        return self.base_url + f.path

    def to_json(self) -> str:
        data = {
            "source": self.source,
            "version": self.version,
            "license": self.license,
            "homepage": self.homepage,
            "base_url": self.base_url,
            "files": [{"path": f.path, "sha256": f.sha256, "size": f.size} for f in self.files],
        }
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def parse_manifest(raw: str) -> Manifest:
    d = json.loads(raw)
    return Manifest(
        source=d["source"],
        version=d["version"],
        license=d["license"],
        homepage=d["homepage"],
        base_url=d["base_url"],
        files=tuple(ManifestFile(f["path"], f["sha256"], int(f["size"])) for f in d["files"]),
    )


def load_manifest(name: str, path: Path | None = None) -> Manifest:
    """Load a committed manifest by source name (or from an explicit path)."""
    if path is not None:
        return parse_manifest(path.read_text(encoding="utf-8"))
    pkg = resources.files("hadith_check.ingest.manifests")
    return parse_manifest((pkg / f"{name}.json").read_text(encoding="utf-8"))
