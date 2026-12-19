"""arq tasks. CPU-bound work runs in threads so the worker's health check keeps beating.

Message text and image bytes arrive as job arguments and are dropped when the task
returns; nothing is logged except event names, timings and statuses.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, ClassVar

from arq.connections import RedisSettings

from hadith_check.api.backends import RESULT_TTL
from hadith_check.config import get_settings
from hadith_check.errors import CheckTimeoutError, ImageRejectedError
from hadith_check.logs import setup_logging

__all__ = ["WorkerSettings", "check_image", "check_text"]

log = logging.getLogger("hadith_check.worker")


async def startup(ctx: dict[str, Any]) -> None:
    from hadith_check.search.factory import build_service

    setup_logging()
    t0 = time.perf_counter()
    ctx["service"] = await asyncio.to_thread(build_service, get_settings())
    ctx["service"].retriever.search("warm up")
    log.info("worker.ready", extra={"ms": round((time.perf_counter() - t0) * 1000)})


async def check_text(ctx: dict[str, Any], text: str, lang: str) -> dict[str, Any]:
    t0 = time.perf_counter()
    res = await asyncio.to_thread(ctx["service"].check, text, lang)
    log.info(
        "job.check_text",
        extra={
            "ms": round((time.perf_counter() - t0) * 1000),
            "statuses": [s.status for s in res.segments],
        },
    )
    out: dict[str, Any] = res.model_dump()
    return out


async def check_image(ctx: dict[str, Any], data: bytes, lang: str) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        res = await asyncio.to_thread(ctx["service"].check_image, data, lang)
    except ImageRejectedError as exc:
        return {"error": exc.code}
    except CheckTimeoutError:
        return {"error": "timeout"}
    finally:
        del data
    log.info(
        "job.check_image",
        extra={
            "ms": round((time.perf_counter() - t0) * 1000),
            "statuses": [s.status for s in res.segments],
        },
    )
    out: dict[str, Any] = res.model_dump()
    return out


_S = get_settings()


class WorkerSettings:
    functions: ClassVar[list[Any]] = [check_text, check_image]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(_S.redis_url)
    max_jobs = _S.api_concurrency
    job_timeout = int(max(_S.text_timeout_seconds, _S.image_timeout_seconds)) + 5
    keep_result = RESULT_TTL
    health_check_interval = 30
    max_tries = 1  # a failed check is reported to the user, never retried silently
