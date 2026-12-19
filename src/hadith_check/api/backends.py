"""Check backends behind one async interface.

LocalBackend runs checks in this process (development and tests). QueueBackend hands
them to the arq worker through Redis (production), so the API stays light and
responsive while the worker holds the model and OCR.

Privacy: queued jobs carry the message text or image bytes. Redis runs without
persistence (nothing reaches disk), the job is removed by arq once a worker picks it
up, and the result (which may contain the text read from an image) is deleted as soon
as the API has read it, at most ``RESULT_TTL`` seconds later.
"""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Engine, text

from hadith_check.config import Settings
from hadith_check.errors import CheckTimeoutError, ImageRejectedError
from hadith_check.schemas import CheckResponse, HadithOut, LangCode

__all__ = ["RESULT_TTL", "CheckBackend", "LocalBackend", "QueueBackend", "SyncService"]

RESULT_TTL = 10  # seconds a finished job's result may stay in Redis


class CheckBackend(Protocol):
    model: str

    async def check(self, message: str, lang: LangCode) -> CheckResponse: ...
    async def check_image(self, data: bytes, lang: LangCode) -> CheckResponse: ...
    async def hadith(self, key: str, lang: LangCode) -> HadithOut | None: ...
    async def ready(self) -> bool: ...
    async def close(self) -> None: ...


class SyncService(Protocol):
    model: str

    def check(self, message: str, lang: LangCode) -> CheckResponse: ...
    def check_image(self, data: bytes, lang: LangCode) -> CheckResponse: ...
    def hadith(self, key: str, lang: LangCode) -> HadithOut | None: ...
    def ready(self) -> bool: ...


class LocalBackend:
    """Runs a synchronous service in threads, with bounded concurrency and timeouts."""

    def __init__(self, service: SyncService, settings: Settings) -> None:
        self.service = service
        self.model = service.model
        self.settings = settings
        self._slots = asyncio.Semaphore(settings.api_concurrency)

    async def _run(self, timeout: float, fn: Any, *args: Any) -> Any:
        async with self._slots:
            try:
                return await asyncio.wait_for(run_in_threadpool(fn, *args), timeout)
            except TimeoutError as exc:
                raise CheckTimeoutError from exc

    async def check(self, message: str, lang: LangCode) -> CheckResponse:
        res: CheckResponse = await self._run(
            self.settings.text_timeout_seconds, self.service.check, message, lang
        )
        return res

    async def check_image(self, data: bytes, lang: LangCode) -> CheckResponse:
        res: CheckResponse = await self._run(
            self.settings.image_timeout_seconds, self.service.check_image, data, lang
        )
        return res

    async def hadith(self, key: str, lang: LangCode) -> HadithOut | None:
        return await run_in_threadpool(self.service.hadith, key, lang)

    async def ready(self) -> bool:
        return await run_in_threadpool(self.service.ready)

    async def close(self) -> None:
        return None


class QueueBackend:
    """Enqueues checks for the arq worker and waits for the result."""

    def __init__(self, pool: Any, engine: Engine, settings: Settings, model: str) -> None:
        self.pool = pool  # arq.connections.ArqRedis
        self.engine = engine
        self.settings = settings
        self.model = model

    @classmethod
    async def connect(cls, settings: Settings) -> QueueBackend:
        from arq import create_pool
        from arq.connections import RedisSettings
        from sqlalchemy import create_engine

        from hadith_check.embed.constants import MODEL_TAG

        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        engine = create_engine(settings.sqlalchemy_url(), pool_pre_ping=True)
        return cls(pool, engine, settings, MODEL_TAG)

    async def _job(self, name: str, timeout: float, *args: Any) -> dict[str, Any]:
        from arq.constants import result_key_prefix

        job = await self.pool.enqueue_job(name, *args, _expires=timeout)
        try:
            result: dict[str, Any] = await job.result(timeout=timeout, poll_delay=0.05)
        except TimeoutError as exc:
            raise CheckTimeoutError from exc
        finally:
            # Delete the job's result (it may hold text read from an image) right away.
            await self.pool.delete(result_key_prefix + job.job_id)
        return result

    async def check(self, message: str, lang: LangCode) -> CheckResponse:
        out = await self._job("check_text", self.settings.text_timeout_seconds, message, lang)
        return CheckResponse.model_validate(out)

    async def check_image(self, data: bytes, lang: LangCode) -> CheckResponse:
        out = await self._job("check_image", self.settings.image_timeout_seconds, data, lang)
        if "error" in out:
            if out["error"] == "timeout":
                raise CheckTimeoutError
            raise ImageRejectedError(str(out["error"]))
        return CheckResponse.model_validate(out)

    async def hadith(self, key: str, lang: LangCode) -> HadithOut | None:
        from hadith_check.search.details import load_hadiths

        def lookup() -> HadithOut | None:
            with self.engine.connect() as conn:
                _, by_key = load_hadiths(conn, lang, keys=[key])
            return by_key.get(key)

        return await run_in_threadpool(lookup)

    async def ready(self) -> bool:
        """Index loaded in the database and a worker reported healthy recently."""
        from arq.constants import default_queue_name, health_check_key_suffix

        def has_index() -> bool:
            with self.engine.connect() as conn:
                n = conn.execute(
                    text("SELECT count(*) FROM text_chunks WHERE model = :m"), {"m": self.model}
                ).scalar_one()
            return int(n) > 0

        worker = await self.pool.exists(default_queue_name + health_check_key_suffix)
        return bool(worker) and await run_in_threadpool(has_index)

    async def close(self) -> None:
        await self.pool.aclose()
        self.engine.dispose()
