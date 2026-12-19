"""In-memory per-user state: rate limits and language preferences.

Nothing here is written to disk or to a database. Users are identified only by a
salted hash of their Telegram id, and everything is lost when the bot restarts.
"""

from __future__ import annotations

import time
from collections import OrderedDict, deque

__all__ = ["LanguagePrefs", "RateLimiter"]


class RateLimiter:
    """Sliding-window limit: at most ``limit`` events per ``window`` seconds per key."""

    def __init__(self, limit: int, window: float = 3600.0, max_keys: int = 100_000) -> None:
        self.limit = limit
        self.window = window
        self.max_keys = max_keys
        self._events: OrderedDict[str, deque[float]] = OrderedDict()

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        q = self._events.get(key)
        if q is None:
            q = deque()
            self._events[key] = q
            if len(self._events) > self.max_keys:
                self._events.popitem(last=False)
        self._events.move_to_end(key)
        while q and q[0] <= now - self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


class LanguagePrefs:
    """Bounded LRU map of hashed user -> interface language (memory only)."""

    def __init__(self, max_keys: int = 100_000) -> None:
        self.max_keys = max_keys
        self._prefs: OrderedDict[str, str] = OrderedDict()

    def get(self, key: str) -> str | None:
        lang = self._prefs.get(key)
        if lang is not None:
            self._prefs.move_to_end(key)
        return lang

    def set(self, key: str, lang: str) -> None:
        self._prefs[key] = lang
        self._prefs.move_to_end(key)
        if len(self._prefs) > self.max_keys:
            self._prefs.popitem(last=False)
