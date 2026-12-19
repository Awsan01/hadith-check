"""Seeded surface noise for synthetic queries: truncation, word drops and swaps,
typos and removed diacritics. Used only to build test inputs, never in replies.
"""

from __future__ import annotations

import random
import unicodedata

__all__ = ["drop_words", "strip_diacritics", "swap_words", "truncate", "typos"]

# Letters that people commonly confuse or mistype in Arabic.
_AR_CONFUSABLE = {
    "ة": "ه", "ه": "ة", "ى": "ي", "ي": "ى", "أ": "ا", "إ": "ا", "ا": "أ", "آ": "ا",
    "ذ": "ز", "ز": "ذ", "ض": "ظ", "ظ": "ض", "ث": "س", "س": "ص", "ص": "س", "ق": "ك",
    "ك": "ق", "ح": "ه", "ت": "ة", "ء": "",
}  # fmt: skip


def strip_diacritics(text: str) -> str:
    """Remove Arabic diacritics (combining marks), keeping letters."""
    return "".join(
        c
        for c in unicodedata.normalize("NFC", text)
        if not (unicodedata.category(c) == "Mn" and "\u0610" <= c <= "\u06ed")
    )


def truncate(text: str, rng: random.Random, lo: float, hi: float) -> str:
    """Keep a contiguous span of ``lo``..``hi`` of the words (at least 4 words)."""
    words = text.split()
    n = len(words)
    keep = max(min(4, n), round(n * rng.uniform(lo, hi)))
    start = rng.randint(0, n - keep)
    return " ".join(words[start : start + keep])


def drop_words(text: str, rng: random.Random, rate: float) -> str:
    words = text.split()
    kept = [w for w in words if rng.random() >= rate]
    return " ".join(kept if len(kept) >= 3 else words)


def swap_words(text: str, rng: random.Random, n: int) -> str:
    words = text.split()
    for _ in range(n):
        if len(words) < 2:
            break
        i = rng.randrange(len(words) - 1)
        words[i], words[i + 1] = words[i + 1], words[i]
    return " ".join(words)


def typos(text: str, rng: random.Random, rate: float) -> str:
    """Replace letters with commonly confused ones (Arabic) or drop/duplicate (Latin)."""
    out: list[str] = []
    for c in text:
        if rng.random() < rate:
            if c in _AR_CONFUSABLE:
                out.append(_AR_CONFUSABLE[c])
                continue
            if c.isalpha():
                out.append(rng.choice(["", c + c]))
                continue
        out.append(c)
    return "".join(out)
