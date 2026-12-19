"""Run the bot: ``python -m hadith_check.bot`` (long polling)."""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher

from hadith_check.bot.client import ApiClient
from hadith_check.bot.handlers import BotDeps, router
from hadith_check.bot.state import LanguagePrefs, RateLimiter
from hadith_check.config import get_settings
from hadith_check.ingest.manifest import load_manifest
from hadith_check.logs import setup_logging

log = logging.getLogger("hadith_check.bot")


def source_versions() -> dict[str, str]:
    """Version labels for /sources, read from the committed manifests."""
    ha = load_manifest("hadith-api").version[:7]
    he = dict(part.split("-", 1) for part in load_manifest("hadeethenc").version.split())
    return {
        "hadith_api_version": ha,
        "he_ar": he.get("ar", "?"),
        "he_tr": he.get("tr", "?"),
        "he_en": he.get("en", "?"),
    }


async def run() -> int:
    s = get_settings()
    if s.telegram_bot_token is None:
        print("TELEGRAM_BOT_TOKEN is not set (see .env.example)", file=sys.stderr)
        return 2
    if not s.log_hash_salt.get_secret_value():
        print("LOG_HASH_SALT is not set (see .env.example)", file=sys.stderr)
        return 2
    if s.bot_mode != "polling":
        print(
            "Only BOT_MODE=polling is implemented; webhook mode comes with DOMAIN (M5/M6).",
            file=sys.stderr,
        )
        return 2
    api = ApiClient(
        s.api_url,
        s.api_token.get_secret_value() if s.api_token else None,
        timeout=s.text_timeout_seconds,
        image_timeout=s.image_timeout_seconds,
    )
    deps = BotDeps(
        api=api,
        limiter=RateLimiter(s.rate_limit_per_hour),
        prefs=LanguagePrefs(),
        salt=s.log_hash_salt.get_secret_value(),
        bot_username=s.telegram_bot_username,
        source_versions=source_versions(),
    )
    bot = Bot(s.telegram_bot_token.get_secret_value())
    dp = Dispatcher()
    dp.include_router(router)
    log.info("bot.start")
    try:
        await dp.start_polling(bot, deps=deps, allowed_updates=dp.resolve_used_update_types())
    finally:
        await api.close()
        await bot.session.close()
    return 0


def main() -> None:
    setup_logging()
    sys.exit(asyncio.run(run()))


if __name__ == "__main__":
    main()
