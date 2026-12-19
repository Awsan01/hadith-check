import hashlib
from pathlib import Path

import pytest

from hadith_check.ingest.download import ChecksumError, download_manifest
from hadith_check.ingest.manifest import Manifest, ManifestFile, load_manifest, parse_manifest

PAYLOAD = b'{"hello": "world"}'
SHA = hashlib.sha256(PAYLOAD).hexdigest()


def _manifest(sha: str = SHA, base: str = "https://example.org/x/") -> Manifest:
    return Manifest(
        source="demo",
        version="v1",
        license="Unlicense",
        homepage="https://example.org",
        base_url=base,
        files=(ManifestFile("a/b.json", sha, len(PAYLOAD)),),
    )


def test_downloads_verifies_and_caches(tmp_path: Path) -> None:
    calls: list[str] = []

    def fetch(url: str, dest: Path) -> None:
        calls.append(url)
        dest.write_bytes(PAYLOAD)

    events: list[str] = []
    paths = download_manifest(
        _manifest(), tmp_path, fetch=fetch, progress=lambda i, n, f, s: events.append(s)
    )
    assert paths == [tmp_path / "demo" / "a" / "b.json"]
    assert calls == ["https://example.org/x/a/b.json"]
    # Second run: file present with the right checksum, nothing fetched.
    download_manifest(
        _manifest(), tmp_path, fetch=fetch, progress=lambda i, n, f, s: events.append(s)
    )
    assert len(calls) == 1
    assert events == ["downloaded", "cached"]


def test_checksum_mismatch_removes_file(tmp_path: Path) -> None:
    def fetch(url: str, dest: Path) -> None:
        dest.write_bytes(b"tampered")

    with pytest.raises(ChecksumError):
        download_manifest(_manifest(), tmp_path, fetch=fetch)
    assert not (tmp_path / "demo" / "a" / "b.json").exists()


def test_rejects_plain_http(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="non-HTTPS"):
        download_manifest(_manifest(base="http://example.org/"), tmp_path, fetch=lambda u, d: None)


def test_manifest_roundtrip() -> None:
    m = _manifest()
    assert parse_manifest(m.to_json()) == m


def test_committed_hadith_api_manifest_is_pinned() -> None:
    m = load_manifest("hadith-api")
    assert m.license == "Unlicense"
    assert len(m.version) == 40  # full commit SHA
    assert m.version in m.base_url
    assert all(len(f.sha256) == 64 for f in m.files)
    names = {f.path for f in m.files}
    for ed in ("ara-bukhari", "ara-bukhari1", "tur-bukhari", "eng-bukhari"):
        assert f"editions/{ed}.json" in names
