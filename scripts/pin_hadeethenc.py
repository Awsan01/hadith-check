"""Write the pinned manifest for HadeethEnc CSV exports.

Usage: uv run python scripts/pin_hadeethenc.py

Resolves the current versioned CSV for each language (the download page redirects to
``/downloads/csv/HadeethEnc.com_<lang>-v<version>.csv``), downloads it, and records the
versioned path with its SHA-256. HadeethEnc's terms require using the latest version:
re-run this script when ``make check-updates`` reports a newer version.
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

from hadith_check.ingest.download import _USER_AGENT, _fetch, sha256_file
from hadith_check.ingest.manifest import Manifest, ManifestFile

LANGS = ("ar", "tr", "en")
BASE = "https://hadeethenc.com/"
ROOT = Path(__file__).resolve().parents[1]


def resolve(lang: str) -> str:
    req = urllib.request.Request(  # noqa: S310 (fixed https URL)
        f"{BASE}en/browse/download/{lang}/csv", headers={"User-Agent": _USER_AGENT}
    )
    with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310
        url: str = resp.geturl()  # final URL after the redirect; body not needed
    if not url.startswith(BASE + "downloads/csv/"):
        raise SystemExit(f"unexpected download URL for {lang}: {url}")
    return url.removeprefix(BASE)


def main() -> None:
    raw = ROOT / "data" / "raw" / "hadeethenc"
    files = []
    versions = []
    for lang in LANGS:
        path = resolve(lang)
        dest = raw / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            _fetch(BASE + path, dest)
        files.append(ManifestFile(path, sha256_file(dest), dest.stat().st_size))
        versions.append(path.rsplit("_", 1)[-1].removesuffix(".csv"))
        print(f"pinned {path}")
    m = Manifest(
        source="hadeethenc",
        version=" ".join(versions),
        license="HadeethEnc terms (republish unmodified, credit source and version)",
        homepage="https://hadeethenc.com/",
        base_url=BASE,
        files=tuple(files),
    )
    out = ROOT / "src" / "hadith_check" / "ingest" / "manifests" / "hadeethenc.json"
    out.write_text(m.to_json(), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
