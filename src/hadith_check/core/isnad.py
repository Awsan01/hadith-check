"""Heuristic split of a hadith into its chain of narrators (isnad) and text (matn).

The split is used only to build a *search* field from the matn, because forwarded
messages almost never contain the chain. The full original text is always what is
displayed. The split is a heuristic: every result records the rule that produced it so
that its quality can be evaluated and improved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from hadith_check.core.normalize import skeleton_with_offsets

__all__ = ["IsnadMatn", "SplitMethod", "split_isnad_matn"]


class SplitMethod(StrEnum):
    PROPHET_MARKER = "prophet_marker"  # "... رسول الله ﷺ قال: <matn>"
    QALA_MARKER = "qala_marker"  # last "قال:" before the text
    NARRATED_PREFIX = "narrated_prefix"  # English "Narrated X: <matn>"
    NONE = "none"  # no split found; matn = whole text


@dataclass(frozen=True, slots=True)
class IsnadMatn:
    isnad: str
    matn: str
    method: SplitMethod


# Patterns run on the folded skeleton (no diacritics, unified alef, ى→ي, ة→ه).
_PROPHET = r"(?:رسول الله|النبي|نبي الله)"
_SALLA = r"(?:\s*\(?\s*صلي الله عليه (?:وعلي اله )?وسلم\s*\)?)"
_SPEECH = r"(?P<speech>\s*[،,]?\s*(?:قال|يقول|انه قال|فقال|قال لنا|يقول لنا)\b)?"
_PROPHET_RE = re.compile(_PROPHET + _SALLA + r"?" + _SPEECH + r"\s*[:،,.]?\s*")
# Start of the clause that mentions the Prophet when no speech verb follows, e.g.
# "... يقول اشتكى النبي ﷺ فلم يقم" → matn starts at "اشتكى".
_CLAUSE_START_RE = re.compile(r"(?:[،,:]|\b(?:قال|قالت|يقول|تقول|سمعت|ان|انه|انها|عن)\b)\s*")
_CLAUSE_LOOKBACK = 60
# "قال رسول الله ﷺ: ..." — the speech verb comes before the Prophet's name.
_PRE_SPEECH_RE = re.compile(r"\b(?:قال|فقال|يقول)\s*$")
# Compilers' remarks that follow the matn (e.g. Tirmidhi's "قال أبو عيسى ..."): not matn.
_COMMENTARY_RE = re.compile(
    r"\s*[.‏]*\s*\b(?:قال ابو عيسي|قال ابو داود|قال ابو عبد الرحمن|قال ابو الحسن)\b"
)
_QALA_RE = re.compile(r"\b(?:قال|قالت|يقول|تقول)\s*:\s*")
_NARRATED_RE = re.compile(r"^\s*(?:narrated|it was narrated (?:from|that))\b[^:]{0,200}:\s*")

# A matn shorter than this (folded chars) is not trusted: keep the whole text instead.
_MIN_MATN = 8


def _map_back(text: str, offsets: list[int], skel_pos: int) -> int:
    return len(text) if skel_pos >= len(offsets) else offsets[skel_pos]


def split_isnad_matn(text: str) -> IsnadMatn:
    """Split ``text`` (original, with diacritics) into isnad and matn.

    Both parts are slices of the original string, so diacritics are preserved.
    """
    skel, offsets = skeleton_with_offsets(text)

    end = len(skel)
    c = _COMMENTARY_RE.search(skel)
    if c and c.start() >= _MIN_MATN:
        end = c.start()

    m = _PROPHET_RE.search(skel, 0, end)
    if m and end - m.end() >= _MIN_MATN:
        start = m.end()
        pre_speech = _PRE_SPEECH_RE.search(skel, max(0, m.start() - 12), m.start())
        if m.group("speech") is None and pre_speech is None:
            window_from = max(0, m.start() - _CLAUSE_LOOKBACK)
            starts = list(_CLAUSE_START_RE.finditer(skel, window_from, m.start()))
            start = starts[-1].end() if starts else m.start()
        return _result(text, offsets, start, end, SplitMethod.PROPHET_MARKER)

    qalas = list(_QALA_RE.finditer(skel, 0, end))
    if qalas and end - qalas[-1].end() >= _MIN_MATN:
        return _result(text, offsets, qalas[-1].end(), end, SplitMethod.QALA_MARKER)

    m = _NARRATED_RE.search(skel, 0, end)
    if m and end - m.end() >= _MIN_MATN:
        return _result(text, offsets, m.end(), end, SplitMethod.NARRATED_PREFIX)

    return _result(text, offsets, 0, end, SplitMethod.NONE)


def _result(text: str, offsets: list[int], start: int, end: int, method: SplitMethod) -> IsnadMatn:
    a = _map_back(text, offsets, start)
    b = _map_back(text, offsets, end)
    return IsnadMatn(text[:a].strip(), text[a:b].strip(), method)
