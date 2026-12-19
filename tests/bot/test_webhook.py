from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from hadith_check.bot.webhook import WEBHOOK_PATH, create_webhook_app, webhook_url

SECRET = "x" * 32


def test_webhook_requires_secret_and_feeds_dispatcher() -> None:
    dp = MagicMock()
    dp.feed_webhook_update = AsyncMock()
    bot = MagicMock()
    deps = object()
    c = TestClient(create_webhook_app(dp, bot, SECRET, deps=deps))
    update = {"update_id": 1}
    assert c.post(WEBHOOK_PATH, json=update).status_code == 401
    bad = {"X-Telegram-Bot-Api-Secret-Token": "wrong"}
    assert c.post(WEBHOOK_PATH, json=update, headers=bad).status_code == 401
    dp.feed_webhook_update.assert_not_awaited()
    ok = {"X-Telegram-Bot-Api-Secret-Token": SECRET}
    assert c.post(WEBHOOK_PATH, json=update, headers=ok).json() == {"ok": True}
    dp.feed_webhook_update.assert_awaited_once_with(bot, update, deps=deps)
    assert c.get("/healthz").status_code == 200


def test_webhook_rejects_short_secret_and_builds_url() -> None:
    with pytest.raises(ValueError, match="at least 16"):
        create_webhook_app(MagicMock(), MagicMock(), "short")
    assert webhook_url("bot.example.org") == "https://bot.example.org/telegram/webhook"
