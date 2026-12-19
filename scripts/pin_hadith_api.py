"""Write the pinned manifest for fawazahmed0/hadith-api at a given commit.

Usage: uv run python scripts/pin_hadith_api.py <commit-sha>

Downloads editions.json at that commit, selects the Arabic (standard and
no-diacritics), Turkish and English editions, downloads each file, and records
its SHA-256 and size. Re-run only to move to a new upstream version.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from hadith_check.ingest.download import _fetch, sha256_file
from hadith_check.ingest.manifest import Manifest, ManifestFile

LANGS = {"Arabic", "Turkish", "English"}
ROOT = Path(__file__).resolve().parents[1]


def main(sha: str) -> None:
    if len(sha) != 40:
        sys.exit("pass a full 40-character commit SHA")
    base_url = f"https://raw.githubusercontent.com/fawazahmed0/hadith-api/{sha}/"
    raw = ROOT / "data" / "raw" / "hadith-api"
    raw.mkdir(parents=True, exist_ok=True)
    meta = ["editions.json", "info.json", "LICENSE"]
    for p in meta:
        _fetch(base_url + p, raw / p)
    editions = json.loads((raw / "editions.json").read_text(encoding="utf-8"))
    paths = list(meta)
    for coll in editions.values():
        for ed in coll["collection"]:
            if ed["language"] in LANGS:
                paths.append(f"editions/{ed['name']}.json")
    files = []
    for p in paths:
        dest = raw / p
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            _fetch(base_url + p, dest)
        files.append(ManifestFile(p, sha256_file(dest), dest.stat().st_size))
        print(f"pinned {p}")
    m = Manifest(
        source="hadith-api",
        version=sha,
        license="Unlicense",
        homepage="https://github.com/fawazahmed0/hadith-api",
        base_url=base_url,
        files=tuple(files),
    )
    out = ROOT / "src" / "hadith_check" / "ingest" / "manifests" / "hadith-api.json"
    out.write_text(m.to_json(), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main(sys.argv[1])
