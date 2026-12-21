"""Which source texts are really "not in the corpus" (the not-in-corpus negatives).

A not-in-corpus negative is a query made from a source hadith S that is removed from the
search (a held-out hadith, or the source of a leave-gold-out query). It is a fair
negative only if nothing *searchable* still holds S's text. Two checks, both on the
normalized Arabic matn, against every other searchable cluster C (not S's own cluster
and not the held-out ones):

(a) C contains S: ``word_similarity(S, C) >= MAX_SIM``;
(b) C covers at least half of S: ``word_similarity(C, S) >= MAX_SIM`` and C has at least
    ``COVER_SHARE`` of S's words.

S is a negative only if neither holds for any C. Check (a) alone, used before
2026-12-21, missed texts that are in the corpus under another number but with extra
words around them (eval/reports/README.md, entry 10). A short saying that only occurs
inside S does not satisfy (b): a message that wraps a real short hadith in a longer,
different text should not be FOUND, so it stays a negative (the conservative choice).
"""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from sqlalchemy import Engine, text

__all__ = [
    "COVER_SHARE",
    "MAX_SIM",
    "PREFILTER_SIM",
    "Overlap",
    "Verdict",
    "check_key",
    "check_keys",
    "covers",
    "verdict",
]

MAX_SIM = 0.5
COVER_SHARE = 0.5
# A text that covers half of S always has trigram similarity with S well above this
# (about 0.2 at worst); it only narrows the candidates of check (b). A covering text
# missed here would keep S as a negative, which makes the gate stricter, never looser.
PREFILTER_SIM = 0.2


@dataclass(frozen=True, slots=True)
class Overlap:
    key: str  # the other hadith (C)
    s_in_c: float  # word_similarity(S, C)
    c_in_s: float  # word_similarity(C, S)
    c_words: int


@dataclass(frozen=True, slots=True)
class Verdict:
    isolated: bool
    reason: str = ""  # "contained in" / "covered by" / "missing"
    by: str = ""  # the other hadith's key


def covers(c_in_s: float, c_words: int, s_words: int) -> bool:
    """Check (b): C occurs in S and is at least half as long as S."""
    return c_in_s >= MAX_SIM and c_words >= COVER_SHARE * s_words


def verdict(s_words: int, overlaps: Iterable[Overlap]) -> Verdict:
    """Decide from S's overlaps with other searchable texts (checks (a) and (b))."""
    for o in overlaps:
        if o.s_in_c >= MAX_SIM:
            return Verdict(False, "contained in", o.key)
        if covers(o.c_in_s, o.c_words, s_words):
            return Verdict(False, "covered by", o.key)
    return Verdict(True)


_SOURCE_SQL = text(
    """
    SELECT h.cluster_id, t.matn_search FROM hadiths h
    JOIN hadith_texts t ON t.hadith_id = h.id AND t.role = 'original'
    WHERE h.key = :k ORDER BY length(t.matn_search) DESC LIMIT 1
    """
)
# (a) through the trigram index: other texts that contain S.
_CONTAINED_SQL = text(
    """
    SELECT h.key, word_similarity(:q, t.matn_search), word_similarity(t.matn_search, :q),
           coalesce(array_length(string_to_array(t.matn_search, ' '), 1), 0)
    FROM hadith_texts t JOIN hadiths h ON h.id = t.hadith_id
    WHERE t.role = 'original' AND h.cluster_id <> ALL(:excl) AND :q <% t.matn_search
    """
)
# (b) candidates by symmetric trigram similarity, then the exact checks in Python.
_COVER_SQL = text(
    """
    SELECT h.key, word_similarity(:q, t.matn_search), word_similarity(t.matn_search, :q),
           coalesce(array_length(string_to_array(t.matn_search, ' '), 1), 0)
    FROM hadith_texts t JOIN hadiths h ON h.id = t.hadith_id
    WHERE t.role = 'original' AND h.cluster_id <> ALL(:excl) AND t.matn_search % :q
    """
)


def check_key(engine: Engine, key: str, excluded: Collection[int] = ()) -> Verdict:
    """Verdict for one hadith key; ``excluded`` are clusters that are not searchable."""
    with engine.connect() as conn:
        row = conn.execute(_SOURCE_SQL, {"k": key}).first()
        if row is None:
            return Verdict(False, "missing")
        cid, q = int(row[0]), str(row[1])
        excl = sorted({cid, *excluded})
        conn.execute(text(f"SET pg_trgm.word_similarity_threshold = {MAX_SIM}"))
        conn.execute(text(f"SET pg_trgm.similarity_threshold = {PREFILTER_SIM}"))
        rows = [
            *conn.execute(_CONTAINED_SQL, {"q": q, "excl": excl}),
            *conn.execute(_COVER_SQL, {"q": q, "excl": excl}),
        ]
    overlaps = [Overlap(str(k), float(a), float(b), int(n)) for k, a, b, n in rows]
    return verdict(len(q.split()), overlaps)


def check_keys(
    engine: Engine,
    keys: Collection[str],
    excluded: Collection[int],
    cache: Path | None = None,
    workers: int = 4,
) -> dict[str, Verdict]:
    """Verdicts for hadith keys (cached in ``cache``); ``excluded`` are clusters that are
    not searchable (the held-out ones)."""
    known: dict[str, Verdict] = {}
    if cache is not None and cache.exists():
        known = {k: Verdict(**v) for k, v in json.loads(cache.read_text()).items()}
    todo = sorted(k for k in keys if k not in known)
    if todo:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for n, (k, v) in enumerate(
                zip(todo, pool.map(lambda k: check_key(engine, k, excluded), todo), strict=True),
                start=1,
            ):
                known[k] = v
                if n % 100 == 0:
                    print(f"[isolation] {n}/{len(todo)}", flush=True)
        if cache is not None:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({k: asdict(v) for k, v in sorted(known.items())}))
    return {k: known[k] for k in keys}
