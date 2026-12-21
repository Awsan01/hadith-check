"""Bot handler tests with mocked Telegram objects and a fake API client."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from aiogram.enums import ParseMode
from aiogram.types import Message

from hadith_check.bot import handlers as h
from hadith_check.bot.__main__ import source_versions
from hadith_check.bot.client import (
    ApiClient,
    ApiTimeoutError,
    ApiUnavailableError,
    ImageRejectedError,
)
from hadith_check.bot.i18n import I18n
from hadith_check.bot.state import LanguagePrefs, RateLimiter
from hadith_check.schemas import CheckResponse, HadithOut, OcrOut, SegmentOut

SECRET_TEXT = "PRIVATE-MESSAGE-CONTENT-XYZ"


class FakeApi:
    def __init__(
        self,
        exc: Exception | None = None,
        image_exc: Exception | None = None,
        ocr_text: str = "نص مقروء",
    ) -> None:
        self.exc = exc
        self.image_exc = image_exc
        self.ocr_text = ocr_text
        self.checks: list[tuple[str, str]] = []
        self.images: list[tuple[int, str]] = []
        self.lookups: list[tuple[str, str]] = []

    async def check_image(self, data: bytes, lang: str) -> CheckResponse:
        self.images.append((len(data), lang))
        if self.image_exc:
            raise self.image_exc
        ocr = OcrOut(text=self.ocr_text, confidence=80.0, engine="t", langs="ara")
        segs = [SegmentOut(index=0, status="NOT_FOUND")] if self.ocr_text else []
        return CheckResponse(segments=segs, model="m", elapsed_ms=1.0, ocr=ocr)

    async def check(self, text: str, lang: str) -> CheckResponse:
        self.checks.append((text, lang))
        if self.exc:
            raise self.exc
        return CheckResponse(
            segments=[SegmentOut(index=0, status="NOT_FOUND")], model="m", elapsed_ms=1.0
        )

    async def hadith(self, key: str, lang: str) -> HadithOut | None:
        self.lookups.append((key, lang))
        if key == "hadith-api:bukhari:1":
            return HadithOut(
                key=key,
                source="hadith-api",
                collection="bukhari",
                collection_name="Sahih al Bukhari",
                number="1",
                original=None,
            )
        return None


def _deps(api: Any = None, limit: int = 20) -> h.BotDeps:
    return h.BotDeps(
        api=api or FakeApi(),
        limiter=RateLimiter(limit),
        prefs=LanguagePrefs(),
        salt="test-salt",
        bot_username="CheckHadithBot",
        source_versions={
            "hadith_api_version": "df57907",
            "he_ar": "v1",
            "he_tr": "v2",
            "he_en": "v3",
        },
    )


def _message(
    text: str | None = None, lang: str = "tr", chat: str = "private", **kw: Any
) -> MagicMock:
    m = MagicMock()
    m.text = text
    m.caption = kw.get("caption")
    m.photo = kw.get("photo")
    m.from_user = SimpleNamespace(id=12345, language_code=lang)
    m.chat = SimpleNamespace(id=777, type=chat)
    m.reply_to_message = kw.get("reply_to")
    m.answer = AsyncMock()
    m.reply = AsyncMock()
    m.bot = MagicMock()
    m.bot.send_chat_action = AsyncMock()
    return m


def _answers(m: MagicMock) -> list[str]:
    return [c.args[0] for c in m.answer.await_args_list]


async def test_check_replies_in_user_language_with_safety_and_buttons(
    caplog: pytest.LogCaptureFixture,
) -> None:
    deps = _deps()
    m = _message(SECRET_TEXT, lang="tr")
    with caplog.at_level(logging.DEBUG):
        await h.on_private_text(m, deps)
    assert deps.api.checks == [(SECRET_TEXT, "tr")]  # type: ignore[attr-defined]
    call = m.answer.await_args_list[-1]
    assert I18n("tr").t("safety.not_found") in call.args[0]
    assert I18n("tr").t("safety.not_fatwa") in call.args[0]
    assert call.kwargs["parse_mode"] == ParseMode.HTML
    buttons = call.kwargs["reply_markup"].inline_keyboard[0]
    assert [b.callback_data for b in buttons] == ["sh:n", "src"]
    # Privacy: the message text and the raw user id never reach the logs.
    for rec in caplog.records:
        blob = str(rec.__dict__)
        assert SECRET_TEXT not in blob
        assert "12345" not in blob
    assert any(rec.getMessage() == "check" and rec.__dict__.get("user") for rec in caplog.records)


async def test_rate_limit() -> None:
    deps = _deps(limit=1)
    await h.on_private_text(_message("نص أول للتحقق"), deps)
    m2 = _message("نص ثان للتحقق")
    await h.on_private_text(m2, deps)
    assert len(deps.api.checks) == 1  # type: ignore[attr-defined]
    assert _answers(m2) == [I18n("tr").t("error.rate_limited", limit=1)]


@pytest.mark.parametrize(
    ("exc", "key"),
    [(ApiTimeoutError(), "error.timeout"), (ApiUnavailableError(), "error.unavailable")],
)
async def test_api_errors_are_explained(exc: Exception, key: str) -> None:
    m = _message("bir hadis metni")
    await h.on_private_text(m, _deps(FakeApi(exc)))
    assert _answers(m) == [I18n("tr").t(key)]


async def test_too_long_and_empty() -> None:
    m = _message("x" * 4001, lang="en")
    deps = _deps()
    await h.run_check(m, m.text, deps)
    assert _answers(m) == [I18n("en").t("error.too_long", max_chars=4000)]
    m2 = _message("   ", lang="en")
    await h.run_check(m2, m2.text, deps)
    assert _answers(m2) == [I18n("en").t("error.empty")]
    assert deps.api.checks == []  # type: ignore[attr-defined]


def _photo(size: int = 1000) -> SimpleNamespace:
    return SimpleNamespace(file_id="f", file_size=size)


async def test_photo_with_caption_is_checked_as_text() -> None:
    deps = _deps()
    m = _message(caption="متن الحديث هنا", photo=[_photo()])
    m.document = None
    await h.on_private_image(m, deps)
    assert deps.api.checks == [("متن الحديث هنا", "tr")]  # type: ignore[attr-defined]
    assert deps.api.images == []  # type: ignore[attr-defined]


async def test_photo_without_caption_goes_through_ocr_in_memory() -> None:
    deps = _deps()
    m = _message(photo=[_photo(10), _photo(2000)], lang="ar")
    m.document = None

    async def download(file: object, destination: Any) -> None:
        assert file is m.photo[-1]  # the largest size
        destination.write(b"\x89PNG fake bytes")

    m.bot.download = AsyncMock(side_effect=download)
    await h.on_private_image(m, deps)
    assert deps.api.images == [(len(b"\x89PNG fake bytes"), "ar")]  # type: ignore[attr-defined]
    texts = _answers(m)
    assert I18n("ar").t("ocr.read") in texts[0]
    assert I18n("ar").t("safety.not_fatwa") in texts[-1]


async def test_oversized_or_rejected_images() -> None:
    deps = _deps()
    m = _message(photo=[_photo(6 * 1024 * 1024)], lang="en")
    m.document = None
    await h.on_private_image(m, deps)
    assert _answers(m) == [I18n("en").t("error.image_invalid", max_mb=5)]
    assert deps.api.images == []  # type: ignore[attr-defined]
    deps2 = _deps(FakeApi(image_exc=ImageRejectedError("415")))
    m2 = _message(photo=[_photo()], lang="en")
    m2.document = None
    m2.bot.download = AsyncMock()
    await h.on_private_image(m2, deps2)
    assert _answers(m2) == [I18n("en").t("error.image_invalid", max_mb=5)]


async def test_non_image_document_is_refused() -> None:
    m = _message(lang="tr")
    m.photo = None
    m.document = SimpleNamespace(mime_type="application/pdf", file_size=10)
    await h.on_private_image(m, _deps())
    assert _answers(m) == [I18n("tr").t("error.image_invalid", max_mb=5)]


async def test_ocr_found_no_text() -> None:
    deps = _deps(FakeApi(ocr_text=""))
    m = _message(photo=[_photo()], lang="tr")
    m.document = None
    m.bot.download = AsyncMock()
    await h.on_private_image(m, deps)
    i = I18n("tr")
    assert _answers(m) == [f"{i.t('ocr.no_text')}\n\n{i.t('safety.not_fatwa')}"]


async def test_group_check_needs_reply_and_uses_replied_text() -> None:
    deps = _deps()
    m = _message("/check", chat="group", lang="en")
    await h.cmd_check(m, deps)
    m.reply.assert_awaited_once_with(I18n("en").t("group.reply_needed"))
    target = SimpleNamespace(text="Actions are judged by intentions", caption=None, photo=None)
    m2 = _message("/check", chat="supergroup", lang="en", reply_to=target)
    await h.cmd_check(m2, deps)
    assert deps.api.checks == [("Actions are judged by intentions", "en")]  # type: ignore[attr-defined]
    photo = SimpleNamespace(text=None, caption=None, photo=[_photo()], document=None)
    m3 = _message("/check", chat="group", lang="en", reply_to=photo)
    m3.bot.download = AsyncMock()
    await h.cmd_check(m3, deps)
    assert deps.api.images == [(0, "en")]  # type: ignore[attr-defined]


async def test_lang_callback_sets_preference_in_memory() -> None:
    deps = _deps()
    q = MagicMock()
    q.data = "lang:ar"
    q.from_user = SimpleNamespace(id=12345, language_code="tr")
    q.answer = AsyncMock()
    q.message = MagicMock(spec=Message)
    q.message.edit_text = AsyncMock()
    await h.cb_lang(q, deps)
    q.message.edit_text.assert_awaited_once_with(I18n("ar").t("lang.set"))
    m = _message("/help", lang="tr")
    await h.cmd_help(m, deps)
    assert _answers(m)[0] == I18n("ar").t("help", max_chars=4000)


def _query(data: str) -> MagicMock:
    q = MagicMock()
    q.data = data
    q.from_user = SimpleNamespace(id=1, language_code="en")
    q.answer = AsyncMock()
    q.message = MagicMock(spec=Message)
    q.message.answer = AsyncMock()
    return q


async def test_share_callbacks() -> None:
    deps = _deps()
    q = _query("sh:f:hadith-api:bukhari:1")
    await h.cb_share(q, deps)
    assert deps.api.lookups == [("hadith-api:bukhari:1", "en")]  # type: ignore[attr-defined]
    text = q.message.answer.await_args.args[0]
    assert "@CheckHadithBot" in text
    assert I18n("en").t("safety.not_fatwa") in text
    q2 = _query("sh:f:hadith-api:bukhari:999999")
    await h.cb_share(q2, deps)
    q2.answer.assert_awaited_once_with(I18n("en").t("error.share_expired"), show_alert=True)
    q3 = _query("sh:n")
    await h.cb_share(q3, deps)
    assert (
        I18n("en").t("share.not_found", bot="CheckHadithBot")
        in q3.message.answer.await_args.args[0]
    )


async def test_info_commands() -> None:
    deps = _deps()
    for handler, needle in (
        (h.cmd_start, "hadith"),
        (h.cmd_about, "github.com/Awsan01/hadith-check"),
        (h.cmd_privacy, "PRIVACY.md"),
        (h.cmd_sources, "HadeethEnc.com"),
    ):
        m = _message("/x", lang="en")
        await handler(m, deps)
        assert needle in _answers(m)[0]
    m = _message("/sources", lang="en")
    await h.cmd_sources(m, deps)
    assert "df57907" in _answers(m)[0]
    assert "v2" in _answers(m)[0]


def test_rate_limiter_window() -> None:
    rl = RateLimiter(2, window=10)
    assert rl.allow("u", now=0)
    assert rl.allow("u", now=1)
    assert not rl.allow("u", now=5)
    assert rl.allow("u", now=10.5)  # first event left the window
    assert rl.allow("other", now=5)


def test_bounded_state() -> None:
    p = LanguagePrefs(max_keys=2)
    p.set("a", "ar")
    p.set("b", "tr")
    p.set("c", "en")
    assert p.get("a") is None
    assert p.get("c") == "en"
    rl = RateLimiter(1, max_keys=2)
    for k in "abc":
        rl.allow(k, now=0)
    assert len(rl._events) == 2


def test_source_versions_from_manifests() -> None:
    v = source_versions()
    assert v["hadith_api_version"] == "df57907"
    assert v["he_tr"].startswith("v")


async def test_api_client() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer tok"
        if request.url.path == "/v1/check":
            body = CheckResponse(segments=[], model="m", elapsed_ms=1.0).model_dump()
            return httpx.Response(200, json=body)
        if request.url.path.endswith("missing"):
            return httpx.Response(404)
        return httpx.Response(504)

    c = ApiClient("http://api", "tok", transport=httpx.MockTransport(handler))
    assert (await c.check("t", "en")).model == "m"
    assert await c.hadith("missing", "en") is None
    with pytest.raises(ApiUnavailableError):
        await c.hadith("other", "en")
    await c.close()

    c2 = ApiClient("http://api", transport=httpx.MockTransport(lambda r: httpx.Response(504)))
    with pytest.raises(ApiTimeoutError):
        await c2.check("t", "en")
    await c2.close()


def test_keyboard_has_one_share_per_segment() -> None:
    i = I18n("en")
    assert h._keyboard(i, ()) is None
    single = h._keyboard(i, ("sh:n",))
    assert single is not None
    assert [b.callback_data for b in single.inline_keyboard[0]] == ["sh:n", "src"]
    multi = h._keyboard(i, ("sh:f:hadith-api:bukhari:1", "sh:n"))
    assert multi is not None
    shares, sources = multi.inline_keyboard
    assert [b.callback_data for b in shares] == ["sh:f:hadith-api:bukhari:1", "sh:n"]
    assert [b.text for b in shares] == [f"{i.t('button.share')} 1", f"{i.t('button.share')} 2"]
    assert [b.callback_data for b in sources] == ["src"]
