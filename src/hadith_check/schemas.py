"""API schemas shared by the service and the bot.

Every text and grade carries its provenance so that the bot can credit it. Texts are
verbatim from the source; nothing in these objects is generated.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

__all__ = [
    "MAX_IMAGE_BYTES",
    "MAX_TEXT_CHARS",
    "CheckRequest",
    "CheckResponse",
    "Credit",
    "GradeOut",
    "HadithOut",
    "LangCode",
    "MatchOut",
    "OcrOut",
    "SegmentOut",
    "TextOut",
]

MAX_TEXT_CHARS = 4000
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # JPEG, PNG or WEBP
LangCode = Literal["ar", "tr", "en"]
StatusCode = Literal["FOUND", "CLOSEST", "NOT_FOUND"]


class Credit(BaseModel):
    source: str  # "hadith-api" | "hadeethenc"
    edition: str  # e.g. "ara-bukhari", "hadeethenc-tr"
    version: str  # pinned commit or published version, e.g. "v1.71.0"
    license: str
    url: str  # file the text was taken from


class TextOut(BaseModel):
    lang: LangCode
    text: str  # verbatim
    translator: str | None = None  # as stated by the source
    takhrij: str | None = None  # the source's own attribution line, verbatim
    link: str | None = None  # where a reader can see this text at the source
    credit: Credit


class GradeOut(BaseModel):
    grader: str  # verbatim
    grade: str  # verbatim
    source: str
    edition: str
    version: str


class HadithOut(BaseModel):
    key: str  # e.g. "hadith-api:bukhari:1"
    source: str
    collection: str  # slug, e.g. "bukhari"
    collection_name: str  # as given by the source
    number: str
    original: TextOut | None  # Arabic text with diacritics
    translation: TextOut | None = None  # published translation in the requested language
    grades: list[GradeOut] = Field(default_factory=list)


class MatchOut(BaseModel):
    cluster_id: int
    hadiths: list[HadithOut]  # the same text in each collection, shown separately
    dense: float
    lexical: float
    # Near-identical wordings grouped with this match (policy Q9): listed as "similar
    # wording also in", each with its own number and gradings; never "the same hadith".
    similar: list[HadithOut] = Field(default_factory=list)


class SegmentOut(BaseModel):
    index: int
    status: StatusCode
    matches: list[MatchOut] = Field(default_factory=list)


class CheckRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    lang: LangCode = "en"


class OcrOut(BaseModel):
    """Text read from an image (used only as the search query; shown back to the user
    so they can see what was searched)."""

    text: str
    confidence: float
    engine: str
    langs: str
    # Below the calibrated cut-off (ocr.engine.is_low_confidence): the text was not
    # searched; the reply shows it and asks the user to send the text instead.
    low_confidence: bool = False


class CheckResponse(BaseModel):
    segments: list[SegmentOut]
    model: str
    elapsed_ms: float
    ocr: OcrOut | None = None
