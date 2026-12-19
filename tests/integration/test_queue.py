"""API -> Redis -> arq worker -> result, with the fixture corpus (fake encoder).

Needs DATABASE_URL and REDIS_URL; skipped otherwise.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from typing import Any

import pytest
from arq import create_pool
from arq.connections import RedisSettings
from arq.constants import result_key_prefix
from arq.worker import Worker
from sqlalchemy import Engine

from hadith_check.api.backends import QueueBackend
from hadith_check.config import Settings
from hadith_check.errors import ImageRejectedError
from hadith_check.search.retriever import HybridRetriever
from hadith_check.search.service import CheckService
from hadith_check.worker.tasks import check_image, check_text
from tests.integration.conftest import MODEL, FakeEncoder
from tests.integration.test_service import TH

pytestmark = pytest.mark.db


@pytest.fixture
async def queue(indexed_engine: Engine) -> AsyncIterator[tuple[QueueBackend, Any]]:
    url = os.environ.get("REDIS_URL")
    if not url:
        pytest.skip("REDIS_URL not set")
    rs = RedisSettings.from_dsn(url)
    pool = await create_pool(rs)
    await pool.flushdb()
    service = CheckService(
        indexed_engine, HybridRetriever(indexed_engine, FakeEncoder(), MODEL), TH, MODEL
    )

    async def startup(ctx: dict[str, Any]) -> None:
        ctx["service"] = service

    worker = Worker(
        functions=[check_text, check_image],
        redis_pool=pool,
        on_startup=startup,
        keep_result=10,
        health_check_interval=1,
        poll_delay=0.05,
        handle_signals=False,
    )
    task = asyncio.create_task(worker.async_run())
    settings = Settings(text_timeout_seconds=10, image_timeout_seconds=10)
    backend = QueueBackend(pool, indexed_engine, settings, MODEL)
    yield backend, pool
    task.cancel()
    await worker.close()


async def test_text_check_through_queue_leaves_nothing_in_redis(
    queue: tuple[QueueBackend, Any],
) -> None:
    backend, pool = queue
    res = await backend.check("إنما الأعمال بالنيات وإنما لكل امرئ ما نوى", "en")
    assert res.segments[0].status == "FOUND"
    assert res.segments[0].matches[0].hadiths[0].key == "hadith-api:bukhari:1"
    leftovers = [k async for k in pool.scan_iter(match=result_key_prefix + "*")]
    assert leftovers == []  # results are deleted as soon as they are read
    await asyncio.sleep(1.2)
    assert await backend.ready()  # index present and the worker beats


async def test_image_rejection_through_queue(queue: tuple[QueueBackend, Any]) -> None:
    backend, _ = queue
    with pytest.raises(ImageRejectedError) as exc:
        await backend.check_image(b"GIF89a not an image", "en")
    assert exc.value.code == "unsupported"


async def test_hadith_lookup_direct_from_db(queue: tuple[QueueBackend, Any]) -> None:
    backend, _ = queue
    h = await backend.hadith("hadith-api:abudawud:2", "tr")
    assert h is not None
    assert h.translation is not None
