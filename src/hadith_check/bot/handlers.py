"""aiogram handlers. Single purpose: hadith checks only, no open-ended chat.

Message text is sent to the internal API and never stored or logged. Logs carry only
event names, timings, a salted hash of the user id and match statuses.
"""

from __future__ import annotations

import io
import logging
import time
from dataclasses import dataclass
from typing import Any, Protocol

from aiogram import F, Router
from aiogram.enums import ChatAction, ChatType, ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    Document,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
    PhotoSize,
)

from hadith_check.bot.client import ApiTimeoutError, ApiUnavailableError, ImageRejectedError
from hadith_check.bot.format import format_check, format_share
from hadith_check.bot.i18n import LANGS, I18n, lang_from_telegram
from hadith_check.bot.state import LanguagePrefs, RateLimiter
from hadith_check.logs import hash_user
from hadith_check.schemas import MAX_IMAGE_BYTES, MAX_TEXT_CHARS, CheckResponse, HadithOut

__all__ = ["BotDeps", "router"]

log = logging.getLogger("hadith_check.bot")
router = Router(name="hadith_check")
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)
REPO_URL = "https://github.com/Awsan01/hadith-check"
LANG_NAMES = {"ar": "العربية", "tr": "Türkçe", "en": "English"}


class CheckApi(Protocol):
    async def check(self, text: str, lang: str) -> CheckResponse: ...
    async def check_image(self, data: bytes, lang: str) -> CheckResponse: ...
    async def hadith(self, key: str, lang: str) -> HadithOut | None: ...


@dataclass
class BotDeps:
    api: CheckApi
    limiter: RateLimiter
    prefs: LanguagePrefs
    salt: str
    bot_username: str
    source_versions: dict[str, str]  # placeholders for the /sources text


def _user_key(deps: BotDeps, user_id: int | None) -> str:
    return hash_user(user_id or 0, deps.salt)


def _i18n(deps: BotDeps, user: Any) -> I18n:
    if user is None:
        return I18n("en")
    return I18n(deps.prefs.get(_user_key(deps, user.id)) or lang_from_telegram(user.language_code))


def _keyboard(i: I18n, shares: tuple[str, ...]) -> InlineKeyboardMarkup | None:
    """Share and Sources buttons; with several segments, one numbered Share per part."""
    if not shares:
        return None
    sources = InlineKeyboardButton(text=i.t("button.sources"), callback_data="src")
    if len(shares) == 1:
        share = InlineKeyboardButton(text=i.t("button.share"), callback_data=shares[0])
        return InlineKeyboardMarkup(inline_keyboard=[[share, sources]])
    parts = [
        InlineKeyboardButton(text=f"{i.t('button.share')} {n}", callback_data=data)
        for n, data in enumerate(shares, start=1)
    ]
    return InlineKeyboardMarkup(inline_keyboard=[parts, [sources]])


def _sources_text(i: I18n, deps: BotDeps) -> str:
    return i.t(
        "sources", sources_url=f"{REPO_URL}/blob/main/docs/DATA_SOURCES.md", **deps.source_versions
    )


# --- commands ---------------------------------------------------------------------


@router.message(CommandStart())
async def cmd_start(message: Message, deps: BotDeps) -> None:
    await message.answer(_i18n(deps, message.from_user).t("start"), link_preview_options=NO_PREVIEW)


@router.message(Command("help"))
async def cmd_help(message: Message, deps: BotDeps) -> None:
    i = _i18n(deps, message.from_user)
    await message.answer(i.t("help", max_chars=MAX_TEXT_CHARS))


@router.message(Command("about"))
async def cmd_about(message: Message, deps: BotDeps) -> None:
    i = _i18n(deps, message.from_user)
    await message.answer(i.t("about", repo_url=REPO_URL), link_preview_options=NO_PREVIEW)


@router.message(Command("privacy"))
async def cmd_privacy(message: Message, deps: BotDeps) -> None:
    i = _i18n(deps, message.from_user)
    url = f"{REPO_URL}/blob/main/PRIVACY.md"
    await message.answer(i.t("privacy", privacy_url=url), link_preview_options=NO_PREVIEW)


@router.message(Command("sources"))
async def cmd_sources(message: Message, deps: BotDeps) -> None:
    i = _i18n(deps, message.from_user)
    await message.answer(_sources_text(i, deps), link_preview_options=NO_PREVIEW)


@router.message(Command("lang"))
async def cmd_lang(message: Message, deps: BotDeps) -> None:
    i = _i18n(deps, message.from_user)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=LANG_NAMES[c], callback_data=f"lang:{c}") for c in LANGS]
        ]
    )
    await message.answer(i.t("lang.choose"), reply_markup=kb)


@router.callback_query(F.data.startswith("lang:"))
async def cb_lang(query: CallbackQuery, deps: BotDeps) -> None:
    lang = (query.data or "").split(":", 1)[1]
    if lang in LANGS:
        deps.prefs.set(_user_key(deps, query.from_user.id), lang)
        log.info("lang.set", extra={"user": _user_key(deps, query.from_user.id), "lang": lang})
    await query.answer()
    if isinstance(query.message, Message):
        await query.message.edit_text(I18n(lang).t("lang.set"))


@router.callback_query(F.data == "src")
async def cb_sources(query: CallbackQuery, deps: BotDeps) -> None:
    await query.answer()
    if isinstance(query.message, Message):
        i = _i18n(deps, query.from_user)
        await query.message.answer(_sources_text(i, deps), link_preview_options=NO_PREVIEW)


@router.callback_query(F.data.startswith("sh:"))
async def cb_share(query: CallbackQuery, deps: BotDeps) -> None:
    i = _i18n(deps, query.from_user)
    parts = (query.data or "").split(":", 2)
    kind = parts[1] if len(parts) > 1 else "n"
    hadith = None
    if kind == "f" and len(parts) == 3:
        try:
            hadith = await deps.api.hadith(parts[2], i.lang)
        except ApiUnavailableError:
            await query.answer(i.t("error.unavailable"), show_alert=True)
            return
        if hadith is None:
            await query.answer(i.t("error.share_expired"), show_alert=True)
            return
    await query.answer()
    if isinstance(query.message, Message):
        # Plain text (no HTML) so that it forwards cleanly anywhere.
        await query.message.answer(
            format_share(kind, hadith, i, deps.bot_username), link_preview_options=NO_PREVIEW
        )
    log.info("share", extra={"user": _user_key(deps, query.from_user.id), "kind": kind})


# --- checks -----------------------------------------------------------------------

ImageFile = PhotoSize | Document


def _ms(t0: float) -> int:
    return round((time.perf_counter() - t0) * 1000)


async def _admit(message: Message, deps: BotDeps, i: I18n, ukey: str) -> bool:
    if deps.limiter.allow(ukey):
        return True
    log.info("check.rate_limited", extra={"user": ukey, "chat_type": message.chat.type})
    await message.answer(i.t("error.rate_limited", limit=deps.limiter.limit))
    return False


async def _send_result(
    message: Message, resp: CheckResponse, i: I18n, ukey: str, t0: float, kind: str
) -> None:
    reply = format_check(resp, i)  # always one message
    await message.answer(
        reply.text,
        parse_mode=ParseMode.HTML,
        reply_markup=_keyboard(i, reply.shares),
        link_preview_options=NO_PREVIEW,
    )
    log.info(
        kind,
        extra={
            "user": ukey,
            "ms": _ms(t0),
            "lang": i.lang,
            "chat_type": message.chat.type,
            "statuses": [s.status for s in resp.segments],
        },
    )


async def run_check(message: Message, text: str, deps: BotDeps) -> None:
    """Check ``text`` and reply to ``message``. Shared by private chats and /check."""
    user = message.from_user
    i = _i18n(deps, user)
    ukey = _user_key(deps, user.id if user else None)
    text = text.strip()
    if not text:
        await message.answer(i.t("error.empty"))
        return
    if len(text) > MAX_TEXT_CHARS:
        await message.answer(i.t("error.too_long", max_chars=MAX_TEXT_CHARS))
        return
    if not await _admit(message, deps, i, ukey):
        return
    t0 = time.perf_counter()
    if message.bot is not None:
        await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    try:
        resp = await deps.api.check(text, i.lang)
    except ApiTimeoutError:
        log.warning("check.timeout", extra={"user": ukey, "ms": _ms(t0)})
        await message.answer(i.t("error.timeout"))
        return
    except ApiUnavailableError:
        log.warning("check.unavailable", extra={"user": ukey, "ms": _ms(t0)})
        await message.answer(i.t("error.unavailable"))
        return
    await _send_result(message, resp, i, ukey, t0, "check")


async def run_image_check(message: Message, image: ImageFile, deps: BotDeps) -> None:
    """OCR an image and check the text read from it. The image is downloaded into
    memory, sent to the API and discarded; it is never written to disk."""
    user = message.from_user
    i = _i18n(deps, user)
    ukey = _user_key(deps, user.id if user else None)
    invalid = i.t("error.image_invalid", max_mb=MAX_IMAGE_BYTES // (1024 * 1024))
    if image.file_size is not None and image.file_size > MAX_IMAGE_BYTES:
        await message.answer(invalid)
        return
    if not await _admit(message, deps, i, ukey):
        return
    t0 = time.perf_counter()
    bot = message.bot
    if bot is None:
        return
    await bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    buf = io.BytesIO()
    try:
        await bot.download(image, destination=buf)
        data = buf.getvalue()
    finally:
        buf.close()
    try:
        resp = await deps.api.check_image(data, i.lang)
    except ImageRejectedError:
        await message.answer(invalid)
        return
    except ApiTimeoutError:
        log.warning("check_image.timeout", extra={"user": ukey, "ms": _ms(t0)})
        await message.answer(i.t("error.timeout"))
        return
    except ApiUnavailableError:
        log.warning("check_image.unavailable", extra={"user": ukey, "ms": _ms(t0)})
        await message.answer(i.t("error.unavailable"))
        return
    finally:
        del data
    await _send_result(message, resp, i, ukey, t0, "check_image")


def _image_of(message: Message) -> ImageFile | None:
    if message.photo:
        return message.photo[-1]  # largest size
    doc = message.document
    if doc is not None and (doc.mime_type or "").startswith("image/"):
        return doc
    return None


@router.message(Command("check"))
async def cmd_check(message: Message, deps: BotDeps) -> None:
    """In groups (privacy mode on): reply to a message with /check."""
    i = _i18n(deps, message.from_user)
    target = message.reply_to_message
    if target is None:
        await message.reply(i.t("group.reply_needed"))
        return
    text = target.text or target.caption or ""
    if not text:
        image = _image_of(target)
        if image is not None:
            await run_image_check(message, image, deps)
            return
    await run_check(message, text, deps)


@router.message(F.chat.type == ChatType.PRIVATE, F.text, ~F.text.startswith("/"))
async def on_private_text(message: Message, deps: BotDeps) -> None:
    await run_check(message, message.text or "", deps)


@router.message(F.chat.type == ChatType.PRIVATE, F.photo | F.document)
async def on_private_image(message: Message, deps: BotDeps) -> None:
    """A caption is checked as text (more reliable than OCR); otherwise OCR."""
    if message.caption:
        await run_check(message, message.caption, deps)
        return
    image = _image_of(message)
    if image is None:  # a non-image file
        i = _i18n(deps, message.from_user)
        await message.answer(i.t("error.image_invalid", max_mb=MAX_IMAGE_BYTES // (1024 * 1024)))
        return
    await run_image_check(message, image, deps)


@router.message(F.chat.type == ChatType.PRIVATE)
async def on_private_other(message: Message, deps: BotDeps) -> None:
    """Stickers, voice notes...: explain what the bot can check."""
    i = _i18n(deps, message.from_user)
    await message.answer(i.t("help", max_chars=MAX_TEXT_CHARS))
