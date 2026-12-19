"""Load source records into PostgreSQL: idempotent upserts, one transaction per collection.

Re-running is safe: rows are keyed by stable ids (hadith key, edition), so an
interrupted run resumes by simply running again.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import groupby
from typing import Any

from sqlalchemy import Connection, Engine, text
from sqlalchemy.dialects.postgresql import insert

from hadith_check.core.isnad import split_isnad_matn
from hadith_check.core.models import HadithText, Provenance, SourceHadith, TextRole
from hadith_check.core.normalize import normalize
from hadith_check.db.schema import collections, grades, hadith_texts, hadiths

__all__ = ["LoadStats", "link_clusters", "load_hadiths", "text_row"]

# Matns shorter than this (normalized chars) are too generic to link across collections.
MIN_LINK_MATN = 30


@dataclass(slots=True)
class LoadStats:
    collections: int = 0
    hadiths: int = 0
    texts: int = 0
    grades: int = 0


def _prov(p: Provenance) -> dict[str, Any]:
    return {
        "source": p.source,
        "edition": p.edition,
        "version": p.version,
        "license": p.license,
        "url": p.url,
        "upstream_id": p.upstream_id,
        "retrieved_at": p.retrieved_at,
    }


def text_row(hadith_id: int, t: HadithText) -> dict[str, Any]:
    """Build a hadith_texts row: verbatim text plus its normalized search fields."""
    split = split_isnad_matn(t.text)
    matn_search = normalize(split.matn)
    return {
        "hadith_id": hadith_id,
        "lang": t.lang.value,
        "role": t.role.value,
        "text": t.text,
        "translator": t.translator,
        "takhrij": t.takhrij,
        "search_text": normalize(t.text),
        "matn": split.matn,
        "matn_search": matn_search,
        "split_method": split.method.value,
        "matn_hash": hashlib.sha256(matn_search.encode("utf-8")).hexdigest(),
        **_prov(t.provenance),
    }


def _upsert(conn: Connection, table: Any, rows: list[dict[str, Any]], conflict: list[str]) -> None:
    if not rows:
        return
    stmt = insert(table)
    update = {c: stmt.excluded[c] for c in rows[0] if c not in conflict}
    conn.execute(stmt.on_conflict_do_update(index_elements=conflict, set_=update), rows)


def _load_collection(conn: Connection, items: list[SourceHadith]) -> LoadStats:
    first = items[0]
    cid = conn.execute(
        insert(collections)
        .values(slug=first.collection, name=first.collection_name)
        .on_conflict_do_update(index_elements=["slug"], set_={"name": first.collection_name})
        .returning(collections.c.id)
    ).scalar_one()

    h_rows = [
        {
            "key": h.key,
            "collection_id": cid,
            "number": h.number,
            "arabic_number": h.arabic_number,
            "book_ref": h.book_ref,
            "hadith_in_book": h.hadith_in_book,
            "section_name": h.section_name,
            "source_url": h.source_url,
        }
        for h in items
    ]
    _upsert(conn, hadiths, h_rows, ["key"])
    rows = conn.execute(
        text("SELECT key, id FROM hadiths WHERE collection_id = :cid"), {"cid": cid}
    )
    ids: dict[str, int] = {row[0]: row[1] for row in rows}

    t_rows = [text_row(ids[h.key], t) for h in items for t in h.texts]
    _upsert(conn, hadith_texts, t_rows, ["hadith_id", "edition"])

    g_rows = [
        {"hadith_id": ids[h.key], "grader": g.grader, "grade": g.grade, **_prov(g.provenance)}
        for h in items
        for g in h.grades
    ]
    _upsert(conn, grades, g_rows, ["hadith_id", "grader", "grade", "edition"])
    return LoadStats(1, len(h_rows), len(t_rows), len(g_rows))


def load_hadiths(
    engine: Engine,
    records: Iterable[SourceHadith],
    progress: Callable[[str, LoadStats], None] | None = None,
) -> LoadStats:
    """Upsert records grouped by collection (records must arrive grouped)."""
    total = LoadStats()
    for slug, group in groupby(records, key=lambda r: r.collection):
        items = list(group)
        with engine.begin() as conn:
            s = _load_collection(conn, items)
        total.collections += s.collections
        total.hadiths += s.hadiths
        total.texts += s.texts
        total.grades += s.grades
        if progress:
            progress(slug, s)
    return total


_LINK_SQL = text(
    """
    WITH matched AS (
        SELECT t.hadith_id,
               min(t.hadith_id) OVER (PARTITION BY t.matn_hash) AS cluster
        FROM hadith_texts t
        WHERE t.role = :role AND length(t.matn_search) >= :min_len
    ),
    per_hadith AS (
        SELECT h.id, COALESCE(min(m.cluster), h.id) AS cluster
        FROM hadiths h LEFT JOIN matched m ON m.hadith_id = h.id
        GROUP BY h.id
    )
    UPDATE hadiths h
    SET cluster_id = p.cluster
    FROM per_hadith p
    WHERE p.id = h.id AND h.cluster_id IS DISTINCT FROM p.cluster
    """
)


def link_clusters(engine: Engine) -> int:
    """Group hadiths whose normalized Arabic matn is identical (across collections).

    Returns the number of hadiths that share a cluster with at least one other hadith.
    Near-duplicates are left to retrieval (M2); this step only links exact matches.
    """
    with engine.begin() as conn:
        conn.execute(_LINK_SQL, {"role": TextRole.ORIGINAL.value, "min_len": MIN_LINK_MATN})
        linked = conn.execute(
            text(
                "SELECT count(*) FROM hadiths WHERE cluster_id IN "
                "(SELECT cluster_id FROM hadiths GROUP BY cluster_id HAVING count(*) > 1)"
            )
        ).scalar_one()
    return int(linked)
