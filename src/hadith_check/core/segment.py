"""Split a forwarded message into segments that may each contain one hadith.

v0.1 rules (better splitting is planned for M7):
- paragraphs (blank lines) and numbered or bulleted lines start new segments;
- when a paragraph quotes text in «...» (or Arabic/English double quotes) and the quote
  is long enough, the quoted text is used: forwards usually quote the matn;
- tiny fragments are dropped; at most ``MAX_SEGMENTS`` segments are returned.
"""

from __future__ import annotations

import re
from itertools import pairwise

__all__ = ["MAX_SEGMENTS", "MIN_WORDS", "segment"]

MAX_SEGMENTS = 5
MIN_WORDS = 4
_QUOTE_MIN_WORDS = 5

_PARA_RE = re.compile(r"\n\s*\n")
_LIST_RE = re.compile(r"^\s*(?:[-•*▪●◦]|\(?[0-9٠-٩]+[).\-:]|[0-9٠-٩]+\s*[-–])\s+", re.M)
_QUOTE_RE = re.compile(r"«([^«»]+)»|“([^“”]+)”|\"([^\"]+)\"")


def _split_lists(par: str) -> list[str]:
    starts = [m.start() for m in _LIST_RE.finditer(par)]
    if len(starts) < 2:
        return [par]
    bounds = [*starts, len(par)]
    head = par[: starts[0]]
    items = [par[a:b] for a, b in pairwise(bounds)]
    return ([head] if head.strip() else []) + [_LIST_RE.sub("", it, count=1) for it in items]


def _quoted(par: str) -> list[str]:
    quotes = [next(g for g in m.groups() if g) for m in _QUOTE_RE.finditer(par)]
    return [q for q in quotes if len(q.split()) >= _QUOTE_MIN_WORDS]


def segment(message: str) -> list[str]:
    """Return candidate hadith segments of ``message`` (whole message if no split)."""
    text = message.strip()
    if not text:
        return []
    out: list[str] = []
    for par in _PARA_RE.split(text):
        for piece in _split_lists(par):
            quotes = _quoted(piece)
            parts = quotes or [piece]
            out.extend(" ".join(p.split()) for p in parts)
    segs = [s for s in out if len(s.split()) >= MIN_WORDS]
    if not segs:
        return [" ".join(text.split())]
    # Keep order, drop exact duplicates.
    seen: set[str] = set()
    uniq = [s for s in segs if not (s in seen or seen.add(s))]  # type: ignore[func-returns-value]
    return uniq[:MAX_SEGMENTS]
