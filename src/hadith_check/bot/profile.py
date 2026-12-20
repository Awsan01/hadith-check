"""Set the bot's commands, description and short description in AR, TR and EN.

Usage (on the server, or anywhere the token is available as an environment variable):
  docker compose run --rm cli python -m hadith_check.bot.profile [--dry-run]
  (or locally: TELEGRAM_BOT_TOKEN=... uv run python -m hadith_check.bot.profile)

Texts come from src/hadith_check/bot/locales/. English is also set as the default for
users whose Telegram language is something else.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from aiogram import Bot
from aiogram.types import BotCommand

from hadith_check.bot.i18n import LANGS, I18n

COMMANDS = ("start", "help", "check", "lang", "sources", "privacy", "about")


def profile(lang: str) -> dict[str, object]:
    i = I18n(lang)
    return {
        "commands": [BotCommand(command=c, description=i.t(f"cmd.{c}")) for c in COMMANDS],
        "description": i.t("bot.description"),
        "short_description": i.t("bot.short_description"),
    }


async def apply(token: str) -> None:
    bot = Bot(token)
    try:
        for code in (*LANGS, None):  # None = default for every other language
            p = profile(code or "en")
            await bot.set_my_commands(p["commands"], language_code=code)  # type: ignore[arg-type]
            await bot.set_my_description(p["description"], language_code=code)  # type: ignore[arg-type]
            await bot.set_my_short_description(p["short_description"], language_code=code)  # type: ignore[arg-type]
            print(f"set profile for {code or 'default'}")
    finally:
        await bot.session.close()


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true", help="print the texts, call nothing")
    args = p.parse_args()
    if args.dry_run:
        for lang in LANGS:
            pr = profile(lang)
            print(f"[{lang}] {pr['short_description']}")
            for c in pr["commands"]:  # type: ignore[attr-defined]
                print(f"  /{c.command} - {c.description}")
        return 0
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("TELEGRAM_BOT_TOKEN is not set", file=sys.stderr)
        return 2
    asyncio.run(apply(token))
    return 0


if __name__ == "__main__":
    sys.exit(main())
