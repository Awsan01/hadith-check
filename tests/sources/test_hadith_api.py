import hashlib
from datetime import date
from pathlib import Path

import pytest

from hadith_check.core.models import Lang, SourceHadith, TextRole
from hadith_check.ingest.manifest import Manifest, ManifestFile
from hadith_check.sources.hadith_api import format_number, iter_hadiths

RETRIEVED = date(2026, 12, 19)


def fixture_manifest(fixtures_dir: Path) -> Manifest:
    base = fixtures_dir / "hadith-api"
    files = tuple(
        ManifestFile(
            str(p.relative_to(base)),
            hashlib.sha256(p.read_bytes()).hexdigest(),
            p.stat().st_size,
        )
        for p in sorted(base.rglob("*.json"))
    )
    return Manifest(
        source="hadith-api",
        version="0" * 40,
        license="Unlicense",
        homepage="https://github.com/fawazahmed0/hadith-api",
        base_url="https://raw.githubusercontent.com/fawazahmed0/hadith-api/" + "0" * 40 + "/",
        files=files,
    )


@pytest.fixture
def records(fixtures_dir: Path) -> dict[str, SourceHadith]:
    m = fixture_manifest(fixtures_dir)
    return {r.key: r for r in iter_hadiths(m, fixtures_dir, RETRIEVED)}


def test_keys_and_numbers(records: dict[str, SourceHadith]) -> None:
    assert set(records) == {
        "hadith-api:bukhari:1",
        "hadith-api:bukhari:2",
        "hadith-api:abudawud:2",
        "hadith-api:abudawud:1772",
    }
    r = records["hadith-api:bukhari:1"]
    assert r.collection == "bukhari"
    assert r.collection_name == "Sahih al Bukhari"
    assert r.number == "1"
    assert r.source_url is not None
    assert r.source_url.endswith("/editions/ara-bukhari/1.json")


def test_all_editions_attached_with_roles(records: dict[str, SourceHadith]) -> None:
    r = records["hadith-api:abudawud:2"]
    by_edition = {t.provenance.edition: t for t in r.texts}
    assert set(by_edition) == {"ara-abudawud", "ara-abudawud1", "tur-abudawud", "eng-abudawud"}
    assert by_edition["ara-abudawud"].role is TextRole.ORIGINAL
    assert by_edition["ara-abudawud1"].role is TextRole.ORIGINAL_PLAIN
    assert by_edition["tur-abudawud"].role is TextRole.TRANSLATION
    assert by_edition["tur-abudawud"].lang is Lang.TR
    assert by_edition["eng-abudawud"].lang is Lang.EN


def test_text_is_verbatim(records: dict[str, SourceHadith], fixtures_dir: Path) -> None:
    import json

    raw = json.loads((fixtures_dir / "hadith-api/editions/ara-abudawud.json").read_text("utf-8"))
    original = next(h["text"] for h in raw["hadiths"] if h["hadithnumber"] == 2)
    r = records["hadith-api:abudawud:2"]
    ara = next(t for t in r.texts if t.provenance.edition == "ara-abudawud")
    assert ara.text == original


def test_grades_verbatim_with_graders_never_merged(records: dict[str, SourceHadith]) -> None:
    r = records["hadith-api:abudawud:2"]
    pairs = {(g.grader, g.grade) for g in r.grades}
    assert ("Al-Albani", "Sahih") in pairs
    assert ("Zubair Ali Zai", "Daif") in pairs  # differing graders are all kept
    assert len(r.grades) == 4
    assert all(g.provenance.edition == "ara-abudawud" for g in r.grades)


def test_bukhari_has_no_grades(records: dict[str, SourceHadith]) -> None:
    assert records["hadith-api:bukhari:1"].grades == []


def test_provenance_complete(records: dict[str, SourceHadith]) -> None:
    for r in records.values():
        for t in r.texts:
            p = t.provenance
            assert p.source == "hadith-api"
            assert p.license == "Unlicense"
            assert p.version == "0" * 40
            assert p.url.startswith("https://")
            assert p.url.endswith(f"{p.edition}.json")
            assert p.upstream_id == f"{p.edition}:{r.number}"
            assert p.retrieved_at == RETRIEVED


def test_translator_only_when_stated(records: dict[str, SourceHadith]) -> None:
    b = records["hadith-api:bukhari:1"]
    eng = next(t for t in b.texts if t.provenance.edition == "eng-bukhari")
    assert eng.translator == "Muhsin Khan"
    tur = next(t for t in b.texts if t.provenance.edition == "tur-bukhari")
    assert tur.translator is None  # "Unknown" in the source is not shown as a name
    ara = next(t for t in b.texts if t.provenance.edition == "ara-bukhari")
    assert ara.translator is None


@pytest.mark.parametrize(("n", "s"), [(1, "1"), (2.0, "2"), (3017.1, "3017.1")])
def test_format_number(n: float, s: str) -> None:
    assert format_number(n) == s
