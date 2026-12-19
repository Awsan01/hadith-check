"""Adapter for fawazahmed0/hadith-api (Unlicense).

Each collection has aligned editions (same hadith numbers in every language):
``ara-<c>`` (Arabic with diacritics), ``ara-<c>1`` (Arabic without diacritics),
``tur-<c>`` and ``eng-<c>``. Grades are identical across editions; we read them from
the standard Arabic edition and keep every (grader, grade) pair verbatim.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

from hadith_check.core.models import (
    Grade,
    HadithText,
    Lang,
    Provenance,
    SourceHadith,
    TextRole,
)
from hadith_check.ingest.manifest import Manifest

__all__ = ["SOURCE", "format_number", "iter_hadiths"]

log = logging.getLogger(__name__)

SOURCE = "hadith-api"
_LANGS = {"Arabic": Lang.AR, "Turkish": Lang.TR, "English": Lang.EN}
_PUBLIC_BASE = "https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@{version}/editions/"


def format_number(n: int | float) -> str:
    """Render a hadith number as the source gives it (2.0 → "2", 3017.1 → "3017.1")."""
    if isinstance(n, float) and n.is_integer():
        return str(int(n))
    return str(n)


def _role(edition: dict[str, Any]) -> TextRole:
    lang = _LANGS[edition["language"]]
    if lang is not Lang.AR:
        return TextRole.TRANSLATION
    return TextRole.ORIGINAL_PLAIN if edition["name"].endswith("1") else TextRole.ORIGINAL


def _translator(edition: dict[str, Any]) -> str | None:
    author = str(edition.get("author") or "").strip()
    return None if author in {"", "Unknown"} else author


def iter_hadiths(manifest: Manifest, raw_dir: Path, retrieved_at: date) -> Iterator[SourceHadith]:
    """Yield one ``SourceHadith`` per (collection, hadith number), all editions attached."""
    base = raw_dir / manifest.source
    editions_index = json.loads((base / "editions.json").read_text(encoding="utf-8"))
    pinned = {f.path for f in manifest.files}
    public_base = _PUBLIC_BASE.format(version=manifest.version)

    for slug, coll in editions_index.items():
        editions = [
            e
            for e in coll["collection"]
            if e["language"] in _LANGS and f"editions/{e['name']}.json" in pinned
        ]
        std = next((e for e in editions if _role(e) is TextRole.ORIGINAL), None)
        if std is None:
            log.warning("collection %s has no standard Arabic edition; skipped", slug)
            continue
        # Standard Arabic first: it defines the hadith list, the grades and the sections.
        editions.sort(key=lambda e: e is not std)
        data = {
            e["name"]: json.loads(
                (base / "editions" / f"{e['name']}.json").read_text(encoding="utf-8")
            )
            for e in editions
        }
        meta = data[std["name"]]["metadata"]
        sections: dict[str, str] = meta.get("sections", {})
        by_number: dict[str, SourceHadith] = {}

        for e in editions:
            ed_name = e["name"]
            lang = _LANGS[e["language"]]
            role = _role(e)
            for h in data[ed_name]["hadiths"]:
                num = format_number(h["hadithnumber"])
                upstream_id = f"{ed_name}:{num}"
                prov = Provenance(
                    source=SOURCE,
                    edition=ed_name,
                    version=manifest.version,
                    license=manifest.license,
                    url=manifest.base_url + f"editions/{ed_name}.json",
                    upstream_id=upstream_id,
                    retrieved_at=retrieved_at,
                )
                rec = by_number.get(num)
                if rec is None:
                    if e is not std:
                        log.warning("%s: hadith %s missing from %s", slug, num, std["name"])
                        continue
                    ref = h.get("reference") or {}
                    book = ref.get("book")
                    arabic_number = h.get("arabicnumber")
                    rec = SourceHadith(
                        key=f"{SOURCE}:{slug}:{num}",
                        collection=slug,
                        collection_name=meta["name"],
                        number=num,
                        arabic_number=(
                            format_number(arabic_number) if arabic_number is not None else None
                        ),
                        book_ref=int(book) if book is not None else None,
                        hadith_in_book=int(ref["hadith"]) if ref.get("hadith") else None,
                        section_name=(sections.get(str(book)) or None) if book else None,
                        source_url=f"{public_base}{std['name']}/{num}.json",
                    )
                    by_number[num] = rec
                    for g in h.get("grades") or []:
                        rec.grades.append(
                            Grade(grader=g["name"], grade=g["grade"], provenance=prov)
                        )
                elif e is not std:
                    _check_grades(rec, h, prov)

                text = str(h.get("text") or "")
                if text.strip():
                    rec.texts.append(
                        HadithText(
                            lang=lang,
                            role=role,
                            text=text,
                            provenance=prov,
                            translator=_translator(e) if role is TextRole.TRANSLATION else None,
                        )
                    )

        yield from by_number.values()


def _check_grades(rec: SourceHadith, h: dict[str, Any], prov: Provenance) -> None:
    """Grades should be identical across editions; keep any that differ, never merge."""
    known = {(g.grader, g.grade) for g in rec.grades}
    for g in h.get("grades") or []:
        if (g["name"], g["grade"]) not in known:
            log.warning("%s: grade differs in %s; kept separately", rec.key, prov.edition)
            rec.grades.append(Grade(grader=g["name"], grade=g["grade"], provenance=prov))
