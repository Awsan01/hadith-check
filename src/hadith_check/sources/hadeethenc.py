"""Adapter for HadeethEnc, the Encyclopedia of Translated Prophetic Hadiths.

Terms (read 2026-12-19, https://hadeethenc.com/en/home, "Terms and Policies"):
republish without modification, addition or deletion; clearly credit HadeethEnc.com;
mention the version number; keep the version information; send notes on translations
to HadeethEnc; update to the latest version; no inappropriate advertisements.

Each CSV export starts with a comment row holding the language, the version and the
update date, then a header row. The Arabic file holds the Arabic texts. The Turkish and
English files hold the translations, each with its own version.

The grade on each entry is HadeethEnc's own published grading: no individual grader is
named, so the grader is recorded as "HadeethEnc.com". Some grades name a scholar inside
the text itself (e.g. "قال النووي: حديث حسن"); they are kept verbatim.
"""

from __future__ import annotations

import csv
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from hadith_check.core.models import (
    Grade,
    HadithText,
    Lang,
    Provenance,
    SourceHadith,
    TextRole,
)
from hadith_check.ingest.manifest import Manifest

__all__ = ["COLLECTION_NAME", "GRADER", "SOURCE", "CsvExport", "iter_hadiths", "read_export"]

SOURCE = "hadeethenc"
COLLECTION = "hadeethenc"
COLLECTION_NAME = "HadeethEnc — Encyclopedia of Translated Prophetic Hadiths"
GRADER = "HadeethEnc.com"
PUBLISHER = "HadeethEnc.com"

_VERSION_RE = re.compile(r"\(v(\d+\.\d+\.\d+)\)")
_LANG_RE = re.compile(r"_([a-z]{2,3})-v\d")

csv.field_size_limit(sys.maxsize)


@dataclass(frozen=True, slots=True)
class CsvExport:
    lang: Lang
    version: str  # e.g. "1.71.0", read from the file's own header
    rows: list[dict[str, str]]


def read_export(path: Path) -> CsvExport:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        banner = next(reader)[0]
        header = next(reader)
        rows = [dict(zip(header, r, strict=False)) for r in reader if r and r[0].strip()]
    m = _VERSION_RE.search(banner)
    if m is None:
        raise ValueError(f"{path.name}: no version in header banner")
    lm = _LANG_RE.search(path.name)
    if lm is None:
        raise ValueError(f"{path.name}: cannot tell the language from the file name")
    return CsvExport(lang=Lang(lm.group(1)), version=m.group(1), rows=rows)


def _prov(
    manifest: Manifest, path: str, version: str, lang: Lang, hid: str, when: date
) -> Provenance:
    return Provenance(
        source=SOURCE,
        edition=f"{SOURCE}-{lang.value}",
        version=f"v{version}",
        license=manifest.license,
        url=manifest.base_url + path,
        upstream_id=hid,
        retrieved_at=when,
    )


def iter_hadiths(manifest: Manifest, raw_dir: Path, retrieved_at: date) -> Iterator[SourceHadith]:
    exports: dict[Lang, tuple[str, CsvExport]] = {}
    for f in manifest.files:
        exp = read_export(raw_dir / manifest.source / f.path)
        exports[exp.lang] = (f.path, exp)
    if Lang.AR not in exports:
        raise ValueError("HadeethEnc manifest has no Arabic export")

    ar_path, ar = exports[Lang.AR]
    records: dict[str, SourceHadith] = {}
    for row in ar.rows:
        hid = row["id"].strip()
        prov = _prov(manifest, ar_path, ar.version, Lang.AR, hid, retrieved_at)
        rec = SourceHadith(
            key=f"{SOURCE}:{hid}",
            collection=COLLECTION,
            collection_name=COLLECTION_NAME,
            number=hid,
            arabic_number=None,
            book_ref=None,
            hadith_in_book=None,
            section_name=None,
            source_url=row.get("link") or f"https://hadeethenc.com/ar/browse/hadith/{hid}",
        )
        rec.texts.append(
            HadithText(
                lang=Lang.AR,
                role=TextRole.ORIGINAL,
                text=row["hadith_text"],
                provenance=prov,
                takhrij=row.get("takhrij") or None,
            )
        )
        if row.get("grade", "").strip():
            rec.grades.append(Grade(grader=GRADER, grade=row["grade"], provenance=prov))
        records[hid] = rec

    for lang, (path, exp) in exports.items():
        if lang is Lang.AR:
            continue
        for row in exp.rows:
            hid = row["id"].strip()
            found = records.get(hid)
            if found is None or not row.get("hadith_text", "").strip():
                continue
            prov = _prov(manifest, path, exp.version, lang, hid, retrieved_at)
            found.texts.append(
                HadithText(
                    lang=lang,
                    role=TextRole.TRANSLATION,
                    text=row["hadith_text"],
                    provenance=prov,
                    translator=PUBLISHER,
                    takhrij=row.get("takhrij") or None,
                )
            )
            if row.get("grade", "").strip():
                found.grades.append(Grade(grader=GRADER, grade=row["grade"], provenance=prov))

    yield from records.values()
