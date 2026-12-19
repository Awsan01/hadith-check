"""Interface strings in Arabic, Turkish and English.

Only interface text is translated here. Hadith texts, gradings and translations come
verbatim from the sources and are never translated by the bot.
"""

from __future__ import annotations

import json
import string
from functools import lru_cache
from importlib import resources

from hadith_check.core.models import Lang

__all__ = ["LANGS", "I18n", "lang_from_telegram", "placeholders"]

LANGS: tuple[str, ...] = ("ar", "tr", "en")
DEFAULT = "en"


@lru_cache
def _load(lang: str) -> dict[str, str]:
    raw = (resources.files("hadith_check.bot.locales") / f"{lang}.json").read_text("utf-8")
    data: dict[str, str] = json.loads(raw)
    return data


def placeholders(s: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(s) if f}


def lang_from_telegram(code: str | None) -> str:
    """Interface language from Telegram's ``language_code`` (e.g. "tr", "ar-EG")."""
    if not code:
        return DEFAULT
    base = code.split("-")[0].lower()
    return base if base in LANGS else DEFAULT


class I18n:
    def __init__(self, lang: str | Lang) -> None:
        self.lang = str(lang) if str(lang) in LANGS else DEFAULT

    def t(self, key: str, **kwargs: object) -> str:
        s = _load(self.lang).get(key) or _load(DEFAULT)[key]
        return s.format(**kwargs) if kwargs else s

    def collection(self, slug: str, fallback: str) -> str:
        return _load(self.lang).get(f"collection.{slug}", fallback)

    @staticmethod
    def keys(lang: str) -> set[str]:
        return set(_load(lang))

    @staticmethod
    def raw(lang: str) -> dict[str, str]:
        return dict(_load(lang))
