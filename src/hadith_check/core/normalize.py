"""Text normalization for search.

The original text is always kept for display. This module only builds the separate,
lossy *search* form used for indexing and matching. Nothing here is ever shown to users.

Arabic rules (search field only):
- remove diacritics (harakat, tanwin, shadda, sukun, Quranic marks) and tatweel;
- unify alef forms (أ إ آ ٱ → ا), map ى → ي and ة → ه;
- unify hamza carriers (ؤ → و, ئ → ي) and drop the bare hamza ء;
- convert Arabic-Indic digits to Western digits;
- strip punctuation and honorific formulas (ﷺ, صلى الله عليه وسلم, رضي الله عنه, ...).

Latin rules (Turkish and English): case-fold, strip accents (ş → s, ı/İ → i, ...),
strip punctuation and honorifics such as "(peace be upon him)" or "(s.a.v.)".
"""

from __future__ import annotations

import re
import unicodedata

__all__ = ["base_fold", "normalize", "skeleton_with_offsets"]

# Single-character mappings applied after NFKC.
_CHAR_MAP: dict[str, str] = {
    "أ": "ا",
    "إ": "ا",
    "آ": "ا",
    "ٱ": "ا",
    "ٲ": "ا",
    "ٳ": "ا",
    "ى": "ي",
    "ی": "ي",  # Persian yeh
    "ة": "ه",
    "ۀ": "ه",
    "ؤ": "و",
    "ئ": "ي",
    "ء": "",
    "ـ": "",  # tatweel
    "ک": "ك",  # Persian keheh
    # Turkish dotless/dotted i, folded so either spelling matches.
    "ı": "i",
    "İ": "i",
}
# Arabic-Indic (U+0660..9) and Extended Arabic-Indic (U+06F0..9) digits.
for _i in range(10):
    _CHAR_MAP[chr(0x0660 + _i)] = str(_i)
    _CHAR_MAP[chr(0x06F0 + _i)] = str(_i)

_WS_RE = re.compile(r"\s+")


def _fold_char(ch: str) -> str:
    """Fold one already-NFKC character to its search form (may be empty)."""
    mapped = _CHAR_MAP.get(ch, ch)
    out: list[str] = []
    for c in unicodedata.normalize("NFD", mapped):
        cat = unicodedata.category(c)
        if cat == "Mn" or cat == "Cf":
            continue  # diacritics, Quranic marks, RLM/LRM and other format chars
        c = _CHAR_MAP.get(c, c)
        out.append(c.casefold())
    return "".join(out)


def base_fold(text: str) -> str:
    """Fold letters (diacritics, alef/hamza/ya/ta marbuta, case) but keep punctuation."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(_fold_char(ch) for ch in text)


def _strip_punct(text: str) -> str:
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        out.append(" " if cat[0] in "PSZC" else ch)
    return "".join(out)


# Honorific formulas, written naturally; compiled in folded form below.
_HONORIFICS_AR = [
    "صلى الله عليه وآله وسلم",
    "صلى الله عليه وعلى آله وسلم",
    "صلى الله عليه وسلم",
    "عليه الصلاة والسلام",
    "عليه السلام",
    "عليهم السلام",
    "رضي الله عنه",
    "رضي الله عنها",
    "رضي الله عنهما",
    "رضي الله عنهم",
    "رضي الله عنهن",
    "رحمه الله",
    "رحمها الله",
    "عز وجل",
    "جل جلاله",
    "سبحانه وتعالى",
    "تبارك وتعالى",
]
_HONORIFICS_LATIN = [
    "peace be upon him",
    "peace and blessings of allah be upon him",
    "may allah be pleased with him",
    "may allah be pleased with her",
    "may allah be pleased with them",
    "pbuh",
    "saw",
    "saws",
    "s a w",
    "s a w s",
    "sallallahu aleyhi ve sellem",
    "sallallahu aleyhi vesellem",
    "s a v",
    "sav",
    "a s",
    "r a",
    "radiyallahu anh",
    "radiyallahu anha",
    "radiyallahu anhuma",
    "radiyallahu anhum",
]


def _fold_phrase(phrase: str) -> str:
    return _WS_RE.sub(" ", _strip_punct(base_fold(phrase))).strip()


# Short Latin abbreviations that are also ordinary words ("saw", "as", ...): removed only
# when they stand alone inside brackets, e.g. "(s.a.w.)" or "(a.s.)".
_AMBIGUOUS_LATIN = {"saw", "sav", "a s", "r a", "s a w", "s a v"}


def _compile(phrases: set[str]) -> re.Pattern[str]:
    # Longest first so that longer formulas win over their prefixes.
    alts = sorted((re.escape(f).replace(r"\ ", " +") for f in phrases if f), key=len, reverse=True)
    return re.compile(r"(?<!\S)(?:" + "|".join(alts) + r")(?!\S)")


_ALL_HONORIFICS = {_fold_phrase(p) for p in _HONORIFICS_AR + _HONORIFICS_LATIN}
_BRACKET_ONLY_RE = _compile(_ALL_HONORIFICS)
_FREE_TEXT_RE = _compile(_ALL_HONORIFICS - _AMBIGUOUS_LATIN)
_BRACKETED_RE = re.compile(r"[\(\[]([^\(\)\[\]]{1,60})[\)\]]")


def _drop_bracketed_honorifics(folded: str) -> str:
    def repl(m: re.Match[str]) -> str:
        inner = _fold_phrase(m.group(1))
        return " " if _BRACKET_ONLY_RE.fullmatch(inner) else m.group(0)

    return _BRACKETED_RE.sub(repl, folded)


def normalize(text: str) -> str:
    """Return the search form of ``text`` (any of Arabic, Turkish, English or mixed)."""
    folded = base_fold(text)
    folded = _drop_bracketed_honorifics(folded)
    flat = _WS_RE.sub(" ", _strip_punct(folded)).strip()
    flat = _FREE_TEXT_RE.sub(" ", flat)
    return _WS_RE.sub(" ", flat).strip()


def skeleton_with_offsets(text: str) -> tuple[str, list[int]]:
    """Fold ``text`` character by character, keeping punctuation and spacing.

    Returns the folded string and, for each of its characters, the index of the
    original character it came from. Used to find markers (e.g. the isnad/matn
    boundary) on a diacritic-free form and map them back to the original text.
    """
    chars: list[str] = []
    offsets: list[int] = []
    for i, ch in enumerate(text):
        for c in _fold_char_nfkc(ch):
            chars.append(c)
            offsets.append(i)
    return "".join(chars), offsets


def _fold_char_nfkc(ch: str) -> str:
    return "".join(_fold_char(c) for c in unicodedata.normalize("NFKC", ch))
