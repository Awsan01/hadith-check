"""Load the display details of hadiths: verbatim texts, grades, translations, links.

Which hadith of a cluster (the same normalized text in several collections) is shown
first, and with which translation:

1. a hadith-api hadith, preferring one with a published translation in the user's
   language (hadith-api's Turkish and English editions), then the hadith that matched,
   then the canonical collection order;
2. when no hadith-api hadith of the cluster has that translation but HadeethEnc
   publishes one, HadeethEnc's text is shown unchanged as the translation, credited to
   HadeethEnc.com with its version and a link to the full entry;
3. a cluster found only in HadeethEnc shows HadeethEnc's own texts, unchanged.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence

from sqlalchemy import Connection, text

from hadith_check.schemas import Credit, GradeOut, HadithOut, LangCode, TextOut

__all__ = [
    "COLLECTION_ORDER",
    "MAX_HADITHS_PER_MATCH",
    "hadith_link",
    "load_hadiths",
    "order_for_display",
]

MAX_HADITHS_PER_MATCH = 4
COLLECTION_ORDER = [
    "bukhari",
    "muslim",
    "abudawud",
    "tirmidhi",
    "nasai",
    "ibnmajah",
    "malik",
    "nawawi",
    "qudsi",
    "dehlawi",
    "hadeethenc",
]
_JSDELIVR = (
    "https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@{version}/editions/{edition}/{n}.json"
)
_HADEETHENC = "https://hadeethenc.com/{lang}/browse/hadith/{n}"


def hadith_link(source: str, edition: str, version: str, number: str, lang: str) -> str | None:
    """Public link to one hadith in one edition at its source."""
    if source == "hadith-api":
        return _JSDELIVR.format(version=version, edition=edition, n=number)
    if source == "hadeethenc":
        return _HADEETHENC.format(lang=lang, n=number)
    return None


_HADITHS_SQL = text(
    """
    SELECT h.id, h.key, h.cluster_id, h.number, c.slug, c.name
    FROM hadiths h JOIN collections c ON c.id = h.collection_id
    WHERE h.cluster_id = ANY(:cids) OR h.key = ANY(:keys)
    """
)
_TEXTS_SQL = text(
    """
    SELECT hadith_id, lang, role, text, translator, takhrij,
           source, edition, version, license, url
    FROM hadith_texts
    WHERE hadith_id = ANY(:ids)
      AND (role = 'original' OR (role = 'translation' AND lang = :lang))
    """
)
_GRADES_SQL = text(
    """
    SELECT hadith_id, grader, grade, source, edition, version
    FROM grades WHERE hadith_id = ANY(:ids) ORDER BY id
    """
)


def _text_out(row: Sequence[object], number: str) -> TextOut:
    (_, lang, _, body, translator, takhrij, source, edition, version, lic, url) = row
    return TextOut(
        lang=str(lang),  # type: ignore[arg-type]
        text=str(body),
        translator=translator,  # type: ignore[arg-type]
        takhrij=takhrij,  # type: ignore[arg-type]
        link=hadith_link(str(source), str(edition), str(version), number, str(lang)),
        credit=Credit(
            source=str(source),
            edition=str(edition),
            version=str(version),
            license=str(lic),
            url=str(url),
        ),
    )


def _pick_grades(rows: list[Sequence[object]], lang: str) -> list[GradeOut]:
    """All grades, verbatim and in source order.

    HadeethEnc publishes its grade in each language: show the user's language when it
    exists, otherwise the Arabic one. hadith-api grades are shown as recorded.
    """
    he_editions = {str(r[4]) for r in rows if r[3] == "hadeethenc"}
    he_pick = f"hadeethenc-{lang}" if f"hadeethenc-{lang}" in he_editions else "hadeethenc-ar"
    out: list[GradeOut] = []
    seen: set[tuple[str, str, str]] = set()
    for _, grader, grade, source, edition, version in rows:
        if source == "hadeethenc" and edition != he_pick:
            continue
        k = (str(grader), str(grade), str(source))
        if k in seen:
            continue
        seen.add(k)
        out.append(
            GradeOut(
                grader=str(grader),
                grade=str(grade),
                source=str(source),
                edition=str(edition),
                version=str(version),
            )
        )
    return out


def load_hadiths(
    conn: Connection,
    lang: LangCode,
    cluster_ids: Iterable[int] = (),
    keys: Iterable[str] = (),
    prefer: dict[int, list[int]] | None = None,
) -> tuple[dict[int, list[HadithOut]], dict[str, HadithOut]]:
    """Load hadiths of the given clusters and/or keys.

    Returns (cluster id -> hadiths ordered for display, key -> hadith). Within a cluster
    the matched hadiths (``prefer``) come first, then the canonical collection order;
    at most ``MAX_HADITHS_PER_MATCH`` per cluster.
    """
    cids, ks = list(cluster_ids), list(keys)
    rows = conn.execute(_HADITHS_SQL, {"cids": cids, "keys": ks}).all()
    if not rows:
        return {}, {}
    ids = [int(r[0]) for r in rows]
    texts: dict[int, list[Sequence[object]]] = defaultdict(list)
    for r in conn.execute(_TEXTS_SQL, {"ids": ids, "lang": lang}):
        texts[int(r[0])].append(tuple(r))
    grades: dict[int, list[Sequence[object]]] = defaultdict(list)
    for r in conn.execute(_GRADES_SQL, {"ids": ids}):
        grades[int(r[0])].append(tuple(r))

    by_id: dict[int, tuple[int, HadithOut]] = {}
    for hid, key, cid, number, slug, name in rows:
        ts = texts.get(int(hid), [])
        original = next((t for t in ts if t[2] == "original"), None)
        translation = next((t for t in ts if t[2] == "translation"), None) if lang != "ar" else None
        h = HadithOut(
            key=str(key),
            source=str(key).split(":", 1)[0],
            collection=str(slug),
            collection_name=str(name),
            number=str(number),
            original=_text_out(original, str(number)) if original else None,
            translation=_text_out(translation, str(number)) if translation else None,
            grades=_pick_grades(grades.get(int(hid), []), lang),
        )
        by_id[int(hid)] = (int(cid), h)

    prefer = prefer or {}
    clusters: dict[int, list[tuple[int, HadithOut]]] = defaultdict(list)
    for hid, (cid, h) in by_id.items():
        clusters[cid].append((hid, h))
    ordered = {
        cid: order_for_display(members, lang, prefer.get(cid, []))
        for cid, members in clusters.items()
    }
    by_key = {h.key: h for _, h in by_id.values()}
    return ordered, by_key


def order_for_display(
    members: list[tuple[int, HadithOut]], lang: LangCode, matched: Sequence[int] = ()
) -> list[HadithOut]:
    """The hadiths of one cluster in display order (see the module docstring), at most
    ``MAX_HADITHS_PER_MATCH``. ``members`` are (hadith id, details); ``matched`` lists
    the hadith ids that matched the message, best first."""
    first = {hid: i for i, hid in enumerate(matched)}

    def rank(m: tuple[int, HadithOut]) -> tuple[bool, bool, int, int, float]:
        hid, h = m
        coll = COLLECTION_ORDER.index(h.collection) if h.collection in COLLECTION_ORDER else 99
        num = float(h.number) if h.number.replace(".", "", 1).isdigit() else 0.0
        no_translation = lang != "ar" and h.translation is None
        return (h.source == "hadeethenc", no_translation, first.get(hid, len(first)), coll, num)

    shown = [h for _, h in sorted(members, key=rank)]
    lead = shown[0] if shown else None
    if lead is not None and lang != "ar" and lead.source != "hadeethenc" and not lead.translation:
        he = next((h for h in shown if h.source == "hadeethenc" and h.translation), None)
        if he is not None:
            # Only HadeethEnc translates this text: its translation, unchanged and
            # credited (TextOut.credit, with its version), linked to the full entry.
            shown[0] = lead.model_copy(update={"translation": he.translation})
    return shown[:MAX_HADITHS_PER_MATCH]
