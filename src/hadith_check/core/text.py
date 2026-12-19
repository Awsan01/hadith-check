"""Script detection, the text fed to the embedding model, and chunking of long texts.

The same functions are applied to the indexed corpus and to user queries, so both sides
of every comparison are prepared identically.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from hadith_check.core.models import Lang
from hadith_check.core.normalize import normalize

__all__ = ["Chunk", "chunk_words", "detect_lang", "embedding_text", "is_arabic"]

_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
_LATIN_RE = re.compile(r"[A-Za-zÀ-ɏ]")
_TURKISH_CHARS = set("çğıİöşüÇĞÖŞÜâîû")
_TURKISH_WORDS = {
    "ve", "bir", "bu", "ile", "için", "olan", "dedi", "buyurdu", "allah", "resulullah",
    "peygamber", "nebi", "kim", "her", "değil", "gibi", "rivayet", "şöyle", "ki", "de", "da",
}  # fmt: skip
_ENGLISH_WORDS = {
    "the", "and", "of", "to", "is", "that", "he", "said", "who", "will", "prophet",
    "allah", "messenger", "narrated", "whoever", "his", "for", "not", "be", "with",
}  # fmt: skip
_WORD_RE = re.compile(r"\w+", re.UNICODE)

# Texts longer than this many words are embedded as overlapping windows (about 256
# model tokens per window), so that a forward quoting any part of a long text can match.
CHUNK_MAX_WORDS = 160
CHUNK_STRIDE_WORDS = 120


def is_arabic(text: str) -> bool:
    """True when Arabic letters are the majority of the letters in ``text``."""
    ar = len(_ARABIC_RE.findall(text))
    la = len(_LATIN_RE.findall(text))
    return ar > 0 and ar >= la


def detect_lang(text: str) -> Lang:
    """Best-effort language of a message: Arabic by script, Turkish vs English by cues."""
    if is_arabic(text):
        return Lang.AR
    if any(c in _TURKISH_CHARS for c in text):
        return Lang.TR
    words = [w.casefold() for w in _WORD_RE.findall(text)]
    tr = sum(w in _TURKISH_WORDS for w in words)
    en = sum(w in _ENGLISH_WORDS for w in words)
    return Lang.TR if tr > en else Lang.EN


def embedding_text(text: str) -> str:
    """Text given to the embedding model.

    Arabic is normalized (no diacritics, unified letters, no honorifics) because users
    rarely type diacritics. Turkish and English keep their original form, which the
    model handles well; only whitespace is collapsed.
    """
    if is_arabic(text):
        return normalize(text)
    return " ".join(text.split())


@dataclass(frozen=True, slots=True)
class Chunk:
    no: int
    text: str


def chunk_words(
    text: str, max_words: int = CHUNK_MAX_WORDS, stride: int = CHUNK_STRIDE_WORDS
) -> list[Chunk]:
    """Split ``text`` into overlapping word windows; short texts give a single chunk."""
    if stride <= 0 or stride > max_words:
        raise ValueError("stride must be in 1..max_words")
    words = text.split()
    if len(words) <= max_words:
        return [Chunk(0, " ".join(words))]
    chunks: list[Chunk] = []
    start = 0
    while True:
        window = words[start : start + max_words]
        chunks.append(Chunk(len(chunks), " ".join(window)))
        if start + max_words >= len(words):
            break
        start += stride
    return chunks
