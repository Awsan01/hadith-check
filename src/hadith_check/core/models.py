"""Domain models shared by ingestion, retrieval and the bot.

Every record carries its provenance. Text and grading fields hold source data verbatim.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

__all__ = ["Grade", "HadithText", "Lang", "Provenance", "SourceHadith", "TextRole"]


class Lang(StrEnum):
    AR = "ar"
    TR = "tr"
    EN = "en"


class TextRole(StrEnum):
    """What a text row is, relative to its hadith."""

    ORIGINAL = "original"  # Arabic source text with diacritics (display + search)
    ORIGINAL_PLAIN = "original_plain"  # Arabic source text without diacritics (search aid)
    TRANSLATION = "translation"  # published translation from the data


@dataclass(frozen=True, slots=True)
class Provenance:
    source: str  # e.g. "hadith-api"
    edition: str  # e.g. "ara-bukhari"
    version: str  # pinned upstream version (commit SHA, release number, ...)
    license: str  # SPDX id or license name
    url: str  # where the file was downloaded from
    upstream_id: str  # identifier of the record inside the source
    retrieved_at: date


@dataclass(frozen=True, slots=True)
class Grade:
    """A grading exactly as recorded in the source: never inferred or merged."""

    grader: str
    grade: str
    provenance: Provenance


@dataclass(frozen=True, slots=True)
class HadithText:
    lang: Lang
    role: TextRole
    text: str  # verbatim, for display
    provenance: Provenance
    translator: str | None = None  # as stated by the source; None if not stated
    takhrij: str | None = None  # source's own attribution line, verbatim (e.g. "رواه مسلم")


@dataclass(slots=True)
class SourceHadith:
    """One hadith as identified by a source: a collection plus a number."""

    key: str  # stable id, e.g. "hadith-api:bukhari:1"
    collection: str  # e.g. "bukhari"
    collection_name: str  # e.g. "Sahih al Bukhari" (as given by the source)
    number: str  # hadith number as given by the source, e.g. "1" or "3017.1"
    arabic_number: str | None
    book_ref: int | None  # chapter/book number inside the collection
    hadith_in_book: int | None
    section_name: str | None
    source_url: str | None  # human-readable page for the hadith, if known
    texts: list[HadithText] = field(default_factory=list)
    grades: list[Grade] = field(default_factory=list)
