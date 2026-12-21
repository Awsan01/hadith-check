"""Reply formatting (Telegram HTML). Every check gets exactly one reply message.

Rules (see CLAUDE.md, religious safety):
- hadith texts, gradings, takhrij lines and translations are shown verbatim;
- hadith-api texts may be shortened with "…", a note and a link to the full text;
- HadeethEnc texts are never shortened (its terms forbid deletion): each is shown whole
  or, when it does not fit in the one message, replaced by a line that links to it,
  always with HadeethEnc's credit and version;
- every shown text carries its source credit; every grading its grader and source;
- near-identical wordings (policy Q9) are listed as "similar wording also in", never
  called "the same hadith";
- every reply ends with "This is a search result, not a fatwa", and every NOT_FOUND
  reply also says that not being found does not mean fabricated.

To keep everything in one message, the reply is rendered at decreasing levels of
detail (shorter hadith-api excerpts, then links instead of texts, shorter lists) until
it fits.
"""

from __future__ import annotations

import html
from dataclasses import dataclass

from hadith_check.bot.i18n import I18n
from hadith_check.schemas import CheckResponse, GradeOut, HadithOut, SegmentOut, TextOut

__all__ = [
    "MAX_MESSAGE",
    "TRIM_CHARS",
    "Reply",
    "format_check",
    "format_share",
    "share_data",
    "tg_len",
]

MAX_MESSAGE = 3900  # Telegram allows 4096; keep a margin for entities
TRIM_CHARS = 1200


@dataclass(frozen=True, slots=True)
class Reply:
    text: str  # Telegram HTML, one message
    shares: tuple[str, ...] = ()  # callback data of the Share buttons, one per segment


@dataclass(frozen=True, slots=True)
class _Detail:
    found_chars: int  # hadith-api text limit in FOUND answers (0: link only)
    closest_chars: int  # the same in CLOSEST answers
    he_chars: int  # HadeethEnc texts longer than this are linked, not shown
    list_grades: bool  # gradings on "also in" / "similar wording" lines
    list_max: int  # lines per "also in" / "similar wording" list
    ocr_chars: int  # preview of the text read from an image


LEVELS = (
    _Detail(TRIM_CHARS, 400, 3000, True, 6, 600),
    _Detail(700, 250, 1600, True, 4, 400),
    _Detail(400, 150, 900, False, 3, 300),
    _Detail(200, 0, 500, False, 2, 200),
    _Detail(0, 0, 0, False, 1, 120),
)


def tg_len(s: str) -> int:
    """Length as Telegram counts it (UTF-16 code units)."""
    return len(s.encode("utf-16-le")) // 2


def _e(s: str) -> str:
    return html.escape(s, quote=False)


def _a(url: str, label: str) -> str:
    return f'<a href="{html.escape(url, quote=True)}">{_e(label)}</a>'


def _trim(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    cut = text.rfind(" ", 0, limit)
    return text[: cut if cut > limit // 2 else limit].rstrip() + " …", True


def _credit(t: TextOut, i: I18n) -> str:
    c = t.credit
    if c.source == "hadeethenc":
        return i.t("credit.hadeethenc", edition=c.edition, version=c.version)
    return i.t("credit.hadith_api", edition=c.edition)


def _link_label(t: TextOut, i: I18n, trimmed: bool) -> str:
    if t.credit.source == "hadeethenc":
        return i.t("label.full_entry")
    return i.t("label.full_text") if trimmed else i.t("label.link")


def _text_block(t: TextOut, i: I18n, limit: int, he_limit: int) -> list[str]:
    """A verbatim text with its credit and link. hadith-api texts may be shortened;
    a HadeethEnc text is shown whole or not at all (then only linked)."""
    he = t.credit.source == "hadeethenc"
    shown = len(t.text) <= he_limit if he else limit > 0
    if not shown:
        tail = [_e(i.t("label.text_link_only"))]
        if t.link:
            tail.append(_a(t.link, _link_label(t, i, trimmed=True)))
        tail.append(_e(_credit(t, i)))
        return ["<i>" + " ".join(tail[:1]) + " " + " · ".join(tail[1:]) + "</i>"]
    body, trimmed = (t.text, False) if he else _trim(t.text, limit)
    tail = [_e(_credit(t, i))]
    if t.link:
        tail.append(_a(t.link, _link_label(t, i, trimmed)))
    if trimmed:
        tail.insert(0, _e(i.t("label.text_truncated")))
    return [_e(body), "<i>" + " · ".join(tail) + "</i>"]


def _grades(grades: list[GradeOut], i: I18n) -> str | None:
    if not grades:
        return None  # e.g. Bukhari/Muslim: no grade label is shown (RELIGIOUS_REVIEW Q1)
    sources = ", ".join(dict.fromkeys(g.source for g in grades))
    lines = [f"<b>{_e(i.t('label.grades'))}</b> <i>({_e(sources)})</i>"]
    lines += [f"• {_e(g.grader)}: {_e(g.grade)}" for g in grades]
    return "\n".join(lines)


def _title(h: HadithOut, i: I18n) -> str:
    name = i.collection(h.collection, h.collection_name)
    return f"<b>{_e(name)} · {_e(i.t('label.number', number=h.number))}</b>"


def _hadith_blocks(h: HadithOut, i: I18n, limit: int, he_limit: int) -> list[str]:
    blocks = [_title(h, i)]
    if h.original:
        blocks += _text_block(h.original, i, limit, he_limit)
        if h.original.takhrij:
            blocks.append(f"{_e(i.t('label.takhrij'))} {_e(h.original.takhrij)}")
    g = _grades(h.grades, i)
    if g:
        blocks.append(g)
    if h.translation:
        tr = h.translation
        who = (
            i.t("label.translator", translator=tr.translator)
            if tr.translator
            else i.t("label.translator_unknown")
        )
        blocks.append(f"<b>{_e(i.t('label.translation'))}</b> <i>({_e(who)})</i>")
        blocks += _text_block(tr, i, limit, he_limit)
    return blocks


def _hadith_list(label: str, items: list[HadithOut], i: I18n, d: _Detail) -> str | None:
    """'Same text also in' / 'Similar wording also in': one line per collection, each
    with its own number and (detail permitting) its own gradings, never merged."""
    if not items:
        return None
    lines = [f"<b>{_e(i.t(label))}</b>"]
    for h in items[: d.list_max]:
        number = i.t("label.number", number=h.number)
        name = f"{i.collection(h.collection, h.collection_name)} {number}"
        link = h.original.link if h.original else None
        line = "• " + (_a(link, name) if link else _e(name))
        if d.list_grades and h.grades:
            line += " — " + _e("; ".join(f"{g.grader}: {g.grade}" for g in h.grades))
        lines.append(line)
    if len(items) > d.list_max:
        lines.append(_e(i.t("label.and_more", n=len(items) - d.list_max)))
    return "\n".join(lines)


def share_data(seg: SegmentOut) -> str:
    """Callback data for the Share button (Telegram allows 64 bytes)."""
    if seg.status == "FOUND" and seg.matches and seg.matches[0].hadiths:
        data = f"sh:f:{seg.matches[0].hadiths[0].key}"
        if len(data.encode()) > 64:  # keys are ~30 bytes; this would be a data bug
            raise ValueError(f"hadith key too long for callback data: {data}")
        return data
    return "sh:c" if seg.status == "CLOSEST" else "sh:n"


def _segment_blocks(seg: SegmentOut, total: int, i: I18n, d: _Detail) -> list[str]:
    blocks: list[str] = []
    if total > 1:
        blocks.append(f"<i>{_e(i.t('status.part', n=seg.index + 1, total=total))}</i>")
    if seg.status == "FOUND" and seg.matches:
        blocks.append(f"<b>{_e(i.t('status.found'))}</b>")
        m = seg.matches[0]
        blocks += _hadith_blocks(m.hadiths[0], i, d.found_chars, d.he_chars)
        for label, items in (
            ("label.also_in", m.hadiths[1:]),
            ("label.similar_wording", m.similar),
        ):
            listed = _hadith_list(label, items, i, d)
            if listed:
                blocks.append(listed)
    elif seg.status == "CLOSEST" and seg.matches:
        blocks.append(f"<b>{_e(i.t('status.closest'))}</b>")
        for n, m in enumerate(seg.matches, start=1):
            blocks.append(f"{n}.")
            blocks += _hadith_blocks(m.hadiths[0], i, d.closest_chars, d.he_chars)
            for label, items in (
                ("label.also_in", m.hadiths[1:]),
                ("label.similar_wording", m.similar),
            ):
                listed = _hadith_list(label, items, i, d)
                if listed:
                    blocks.append(listed)
    else:
        blocks.append(f"<b>{_e(i.t('status.not_found'))}</b>")
        blocks.append(_e(i.t("safety.not_found")))
    return blocks


def _ocr_blocks(resp: CheckResponse, i: I18n, d: _Detail) -> list[str]:
    if resp.ocr is None or not resp.ocr.text.strip():
        return []
    preview, _ = _trim(" ".join(resp.ocr.text.split()), d.ocr_chars)
    blocks = [f"<i>{_e(i.t('ocr.read'))}</i>\n{_e(preview)}"]
    if resp.ocr.low_confidence:
        blocks.append(_e(i.t("ocr.low_confidence")))
    return blocks


def _render(resp: CheckResponse, i: I18n, d: _Detail) -> str:
    blocks = _ocr_blocks(resp, i, d)
    if resp.ocr is not None and not resp.ocr.text.strip():
        blocks.append(_e(i.t("ocr.no_text")))
    total = len(resp.segments)
    for seg in resp.segments:
        blocks += _segment_blocks(seg, total, i, d)
    blocks.append(_e(i.t("safety.not_fatwa")))
    return "\n\n".join(blocks)


def _compact(resp: CheckResponse, i: I18n) -> str:
    """Last resort when even the leanest level is too long: status and a link per
    segment, and the safety lines. Always fits (at most ``MAX_SEGMENTS`` segments)."""
    blocks: list[str] = []
    total = len(resp.segments)
    for seg in resp.segments:
        head = f"{seg.index + 1}/{total} " if total > 1 else ""
        key = {"FOUND": "status.found", "CLOSEST": "status.closest"}.get(seg.status)
        if key and seg.matches:
            h = seg.matches[0].hadiths[0]
            link = h.original.link if h.original else None
            name = f"{i.collection(h.collection, h.collection_name)} {h.number}"
            blocks.append(f"{head}<b>{_e(i.t(key))}</b>\n" + (_a(link, name) if link else _e(name)))
        else:
            blocks.append(f"{head}<b>{_e(i.t('status.not_found'))}</b>")
            blocks.append(_e(i.t("safety.not_found")))
    blocks.append(_e(i.t("safety.not_fatwa")))
    return "\n\n".join(blocks)


def format_check(resp: CheckResponse, i18n: I18n) -> Reply:
    """The one reply message for a check, with one Share button per segment."""
    shares = tuple(share_data(s) for s in resp.segments)
    for d in LEVELS:
        text = _render(resp, i18n, d)
        if tg_len(text) <= MAX_MESSAGE:
            return Reply(text, shares)
    return Reply(_compact(resp, i18n), shares)


def format_share(kind: str, hadith: HadithOut | None, i18n: I18n, bot: str) -> str:
    """Short, polite, sourced plain-text message for forwarding to a group."""
    i = i18n
    lines: list[str]
    if kind == "f" and hadith is not None:
        name = i.collection(hadith.collection, hadith.collection_name)
        number = i.t("label.number", number=hadith.number)
        lines = [i.t("share.found", bot=bot, collection=name, number=number)]
        if hadith.grades:
            grades = "; ".join(f"{g.grader}: {g.grade}" for g in hadith.grades)
            lines.append(i.t("share.grades", grades=grades))
        shown = hadith.translation or hadith.original
        link = shown.link if shown else None
        if link:
            lines.append(i.t("share.link", link=link))
    elif kind == "c":
        lines = [i.t("share.closest", bot=bot)]
    else:
        lines = [i.t("share.not_found", bot=bot)]
    lines.append(i.t("safety.not_fatwa"))
    return "\n".join(lines)
