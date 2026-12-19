"""Embedding units: what gets embedded, identified by stable ids.

A unit is one chunk of the matn of one text (an Arabic original or a published
translation). Its id ``<hadith key>|<edition>|<chunk no>`` does not depend on database
row ids, so shards built elsewhere (e.g. on a Kaggle GPU) can be imported anywhere.
The no-diacritics Arabic editions are not embedded: after normalization they are the
same as the standard edition.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from hadith_check.core.isnad import split_isnad_matn
from hadith_check.core.models import SourceHadith, TextRole
from hadith_check.core.text import chunk_words, embedding_text

__all__ = ["EMBEDDED_ROLES", "Unit", "corpus_fingerprint", "iter_units"]

EMBEDDED_ROLES = (TextRole.ORIGINAL, TextRole.TRANSLATION)


@dataclass(frozen=True, slots=True)
class Unit:
    uid: str  # "<hadith key>|<edition>|<chunk no>"
    text: str  # what the model sees


def unit_id(key: str, edition: str, chunk_no: int) -> str:
    return f"{key}|{edition}|{chunk_no}"


def parse_unit_id(uid: str) -> tuple[str, str, int]:
    key, edition, chunk = uid.rsplit("|", 2)
    return key, edition, int(chunk)


def iter_units(records: Iterable[SourceHadith]) -> Iterator[Unit]:
    for rec in records:
        for t in rec.texts:
            if t.role not in EMBEDDED_ROLES:
                continue
            matn = split_isnad_matn(t.text).matn
            text = embedding_text(matn)
            if not text:
                continue
            for ch in chunk_words(text):
                yield Unit(unit_id(rec.key, t.provenance.edition, ch.no), ch.text)


def corpus_fingerprint(units: list[Unit]) -> str:
    """Hash of all unit ids and texts: a resumed build must see the same corpus."""
    h = hashlib.sha256()
    for u in units:
        h.update(u.uid.encode())
        h.update(b"\0")
        h.update(u.text.encode())
        h.update(b"\0")
    return h.hexdigest()
