import hashlib
import io
import shutil
import tarfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from hadith_check.config import get_settings
from hadith_check.index import cli


def _tar(tmp: Path, members: dict[str, bytes]) -> Path:
    path = tmp / "idx.tar"
    with tarfile.open(path, "w") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    yield tmp_path / "data"
    get_settings.cache_clear()


def _run(monkeypatch: pytest.MonkeyPatch, src: Path, sha: str) -> None:
    monkeypatch.setattr(
        "hadith_check.ingest.download._fetch", lambda url, dest: shutil.copy(src, dest)
    )
    cli.main(["fetch", "--url", "https://example.org/idx.tar", "--sha256", sha])


def test_fetch_verifies_and_unpacks(
    tmp_path: Path, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = _tar(
        tmp_path,
        {"BAAI_bge-m3-5617a9f6/meta.json": b"{}", "BAAI_bge-m3-5617a9f6/shard-00000.npz": b"x"},
    )
    _run(monkeypatch, src, hashlib.sha256(src.read_bytes()).hexdigest())
    assert (data_dir / "index" / "BAAI_bge-m3-5617a9f6" / "meta.json").exists()


def test_fetch_rejects_bad_checksum(
    tmp_path: Path, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = _tar(tmp_path, {"a/meta.json": b"{}"})
    with pytest.raises(SystemExit, match="checksum mismatch"):
        _run(monkeypatch, src, "0" * 64)
    assert not (data_dir / "index" / "a").exists()


def test_fetch_refuses_path_traversal(
    tmp_path: Path, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = _tar(tmp_path, {"../escape.txt": b"x"})
    with pytest.raises(tarfile.OutsideDestinationError):
        _run(monkeypatch, src, hashlib.sha256(src.read_bytes()).hexdigest())
    assert not (data_dir / "escape.txt").exists()


def test_fetch_requires_https_and_checksum(data_dir: Path) -> None:
    with pytest.raises(SystemExit):
        cli.main(["fetch", "--url", "http://example.org/x.tar", "--sha256", "0" * 64])
    with pytest.raises(SystemExit):
        cli.main(["fetch", "--url", "https://example.org/x.tar"])
