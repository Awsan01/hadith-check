import csv
import hashlib
import sys
from datetime import date
from pathlib import Path

import pytest

from hadith_check.core.models import Lang, SourceHadith, TextRole
from hadith_check.ingest.manifest import Manifest, ManifestFile
from hadith_check.sources.hadeethenc import GRADER, iter_hadiths, read_export

RETRIEVED = date(2026, 12, 19)
csv.field_size_limit(sys.maxsize)


def fixture_manifest(fixtures_dir: Path) -> Manifest:
    base = fixtures_dir / "hadeethenc"
    files = tuple(
        ManifestFile(
            str(p.relative_to(base)),
            hashlib.sha256(p.read_bytes()).hexdigest(),
            p.stat().st_size,
        )
        for p in sorted(base.rglob("*.csv"))
    )
    return Manifest(
        source="hadeethenc",
        version="test",
        license="HadeethEnc terms (republish unmodified, credit source and version)",
        homepage="https://hadeethenc.com/",
        base_url="https://hadeethenc.com/",
        files=files,
    )


@pytest.fixture
def records(fixtures_dir: Path) -> dict[str, SourceHadith]:
    m = fixture_manifest(fixtures_dir)
    return {r.key: r for r in iter_hadiths(m, fixtures_dir, RETRIEVED)}


def _raw_rows(fixtures_dir: Path, lang: str) -> dict[str, dict[str, str]]:
    path = next((fixtures_dir / "hadeethenc/downloads/csv").glob(f"*_{lang}-v*.csv"))
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        next(reader)
        header = next(reader)
        return {r[0]: dict(zip(header, r, strict=False)) for r in reader}


def test_reads_version_and_language_from_file(fixtures_dir: Path) -> None:
    path = next((fixtures_dir / "hadeethenc/downloads/csv").glob("*_tr-v*.csv"))
    exp = read_export(path)
    assert exp.lang is Lang.TR
    assert exp.version == "1.71.0"
    assert {r["id"] for r in exp.rows} == {"2962", "66541"}


def test_texts_verbatim_with_version_and_credit(
    records: dict[str, SourceHadith], fixtures_dir: Path
) -> None:
    r = records["hadeethenc:2962"]
    by_lang = {t.lang: t for t in r.texts}
    assert set(by_lang) == {Lang.AR, Lang.TR, Lang.EN}
    ar = by_lang[Lang.AR]
    assert ar.role is TextRole.ORIGINAL
    assert ar.text == _raw_rows(fixtures_dir, "ar")["2962"]["hadith_text"]
    assert ar.provenance.version == "v1.8.0"
    tr = by_lang[Lang.TR]
    assert tr.role is TextRole.TRANSLATION
    assert tr.text == _raw_rows(fixtures_dir, "tr")["2962"]["hadith_text"]
    assert tr.translator == "HadeethEnc.com"
    assert tr.provenance.version == "v1.71.0"
    assert tr.provenance.edition == "hadeethenc-tr"
    assert tr.provenance.url.endswith("HadeethEnc.com_tr-v1.71.0.csv")
    assert ar.takhrij == "متفق عليه"


def test_grades_verbatim_per_language(records: dict[str, SourceHadith]) -> None:
    r = records["hadeethenc:66541"]
    grades = {g.provenance.edition: g for g in r.grades}
    assert grades["hadeethenc-ar"].grade == "صحيح"
    assert grades["hadeethenc-ar"].grader == GRADER
    assert grades["hadeethenc-en"].grade.startswith("[")  # kept exactly, brackets included


def test_source_link(records: dict[str, SourceHadith]) -> None:
    assert records["hadeethenc:66541"].source_url == "https://hadeethenc.com/ar/browse/hadith/66541"
