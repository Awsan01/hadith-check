"""Webhook mode (only when DOMAIN is set): Telegram posts updates to this FastAPI app,
served behind Caddy for HTTPS. Every request must carry the secret token that was
registered with Telegram, so nobody else can inject updates.

(No ``from __future__ import annotations`` here: FastAPI resolves annotations at runtime.)
"""

import hmac
import logging
from typing import Annotated, Any

from aiogram import Bot, Dispatcher
from fastapi import FastAPI, Header, HTTPException, Request

__all__ = ["WEBHOOK_PATH", "create_webhook_app", "webhook_url"]

log = logging.getLogger("hadith_check.bot")
WEBHOOK_PATH = "/telegram/webhook"


def webhook_url(domain: str) -> str:
    return f"https://{domain}{WEBHOOK_PATH}"


def create_webhook_app(dp: Dispatcher, bot: Bot, secret: str, **workflow: Any) -> FastAPI:
    if len(secret) < 16:
        raise ValueError("WEBHOOK_SECRET must be at least 16 characters")
    app = FastAPI(title="Hadith Check webhook", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post(WEBHOOK_PATH)
    async def telegram(
        request: Request,
        x_telegram_bot_api_secret_token: Annotated[str | None, Header()] = None,
    ) -> dict[str, bool]:
        got = x_telegram_bot_api_secret_token or ""
        if not hmac.compare_digest(got, secret):
            raise HTTPException(status_code=401, detail="unauthorized")
        update = await request.json()
        await dp.feed_webhook_update(bot, update, **workflow)
        return {"ok": True}

    return app
