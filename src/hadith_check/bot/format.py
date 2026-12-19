"""Reply formatting (Telegram HTML).

Rules (see CLAUDE.md, religious safety):
- hadith texts, gradings, takhrij lines and translations are shown verbatim;
- hadith-api texts longer than ``TRIM_CHARS`` are shortened with "…" and a link to the
  full text; HadeethEnc texts are never shortened (its terms forbid deletion), so long
  ones continue in the next message;
- every shown text carries its source credit; every grading its grader and source;
- every reply ends with "This is a search result, not a fatwa", and every NOT_FOUND
  reply also says that not being found does not mean fabricated.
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
CLOSEST_TRIM_CHARS = 400


@dataclass(frozen=True, slots=True)
class Reply:
    text: str  # Telegram HTML
    share: str | None = None  # callback data for the Share button (last message only)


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


def _text_block(t: TextOut, i: I18n, limit: int) -> list[str]:
    """A verbatim text with its credit and link; shortened only for hadith-api."""
    blocks: list[str] = []
    body = t.text
    trimmed = False
    if t.credit.source != "hadeethenc":
        body, trimmed = _trim(body, limit)
    blocks.append(_e(body))  # plain block: may be split across messages if very long
    tail = [_e(_credit(t, i))]
    if t.link:
        label = i.t("label.full_text") if trimmed else i.t("label.link")
        tail.append(_a(t.link, label))
    if trimmed:
        tail.insert(0, _e(i.t("label.text_truncated")))
    blocks.append("<i>" + " · ".join(tail) + "</i>")
    return blocks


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


def _hadith_blocks(h: HadithOut, i: I18n, limit: int) -> list[str]:
    blocks = [_title(h, i)]
    if h.original:
        blocks += _text_block(h.original, i, limit)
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
        blocks += _text_block(tr, i, limit)
    return blocks


def _also_in(others: list[HadithOut], i: I18n) -> str | None:
    if not others:
        return None
    lines = [f"<b>{_e(i.t('label.also_in'))}</b>"]
    for h in others:
        number = i.t("label.number", number=h.number)
        name = f"{i.collection(h.collection, h.collection_name)} {number}"
        link = h.original.link if h.original else None
        line = "• " + (_a(link, name) if link else _e(name))
        if h.grades:  # each collection keeps its own gradings, never merged
            line += " — " + _e("; ".join(f"{g.grader}: {g.grade}" for g in h.grades))
        lines.append(line)
    return "\n".join(lines)


def share_data(seg: SegmentOut) -> str:
    """Callback data for the Share button (Telegram allows 64 bytes)."""
    if seg.status == "FOUND" and seg.matches and seg.matches[0].hadiths:
        data = f"sh:f:{seg.matches[0].hadiths[0].key}"
        if len(data.encode()) > 64:  # keys are ~30 bytes; this would be a data bug
            raise ValueError(f"hadith key too long for callback data: {data}")
        return data
    return "sh:c" if seg.status == "CLOSEST" else "sh:n"


def _segment_blocks(seg: SegmentOut, total: int, i: I18n) -> list[str]:
    blocks: list[str] = []
    if total > 1:
        blocks.append(f"<i>{_e(i.t('status.part', n=seg.index + 1, total=total))}</i>")
    if seg.status == "FOUND" and seg.matches:
        blocks.append(f"<b>{_e(i.t('status.found'))}</b>")
        hadiths = seg.matches[0].hadiths
        blocks += _hadith_blocks(hadiths[0], i, TRIM_CHARS)
        also = _also_in(hadiths[1:], i)
        if also:
            blocks.append(also)
    elif seg.status == "CLOSEST" and seg.matches:
        blocks.append(f"<b>{_e(i.t('status.closest'))}</b>")
        for n, m in enumerate(seg.matches, start=1):
            h = m.hadiths[0]
            blocks.append(f"{n}.")
            blocks += _hadith_blocks(h, i, CLOSEST_TRIM_CHARS)
            also = _also_in(m.hadiths[1:], i)
            if also:
                blocks.append(also)
    else:
        blocks.append(f"<b>{_e(i.t('status.not_found'))}</b>")
        blocks.append(_e(i.t("safety.not_found")))
    blocks.append(_e(i.t("safety.not_fatwa")))
    return blocks


def _split_plain(block: str, limit: int) -> list[str]:
    """Split a long plain (tag-free) block at whitespace."""
    parts: list[str] = []
    rest = block
    while tg_len(rest) > limit:
        cut = rest.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        # Never cut inside an HTML entity such as &amp;
        amp = rest.rfind("&", 0, cut)
        if amp != -1 and ";" not in rest[amp:cut]:
            cut = amp
        parts.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    parts.append(rest)
    return parts


def _pack(blocks: list[str], i: I18n, limit: int = MAX_MESSAGE) -> list[str]:
    messages: list[str] = []
    current = ""
    cont = f"<i>{_e(i.t('label.continued'))}</i>"
    for block in blocks:
        pieces = _split_plain(block, limit - tg_len(cont) - 2) if tg_len(block) > limit else [block]
        for p in pieces:
            candidate = f"{current}\n\n{p}" if current else p
            if tg_len(candidate) <= limit:
                current = candidate
                continue
            if current:
                messages.append(current)
            current = f"{cont}\n{p}"
    if current:
        messages.append(current)
    return messages


OCR_PREVIEW_CHARS = 300


def format_check(resp: CheckResponse, i18n: I18n) -> list[Reply]:
    """All reply messages for a check, in order; the last one of each segment gets the
    Share button."""
    out: list[Reply] = []
    if resp.ocr is not None:
        if not resp.segments:
            return [Reply(_e(i18n.t("ocr.no_text")))]
        preview, _ = _trim(" ".join(resp.ocr.text.split()), OCR_PREVIEW_CHARS)
        out.append(Reply(f"<i>{_e(i18n.t('ocr.read'))}</i>\n{_e(preview)}"))
    total = len(resp.segments)
    for seg in resp.segments:
        msgs = _pack(_segment_blocks(seg, total, i18n), i18n)
        out += [Reply(m) for m in msgs[:-1]]
        out.append(Reply(msgs[-1], share=share_data(seg)))
    return out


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
