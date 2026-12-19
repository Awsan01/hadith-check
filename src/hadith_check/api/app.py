"""FastAPI app: /healthz, /readyz, /v1/check and /v1/hadith/{key}.

The API is internal (only the bot calls it). It never logs message text.

(No ``from __future__ import annotations`` here: FastAPI resolves dependency
annotations at runtime.)
"""

import asyncio
import hmac
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Protocol

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from hadith_check.config import Settings, get_settings
from hadith_check.schemas import CheckRequest, CheckResponse, HadithOut, LangCode

__all__ = ["CheckBackend", "create_app"]

log = logging.getLogger("hadith_check.api")


class CheckBackend(Protocol):
    model: str

    def check(self, message: str, lang: LangCode) -> CheckResponse: ...
    def hadith(self, key: str, lang: LangCode) -> HadithOut | None: ...
    def ready(self) -> bool: ...


def _default_backend(settings: Settings) -> CheckBackend:
    """Production backend: PostgreSQL + bge-m3 (loads the model, ~2 GB RAM)."""
    from sqlalchemy import create_engine

    from hadith_check.embed.bge_m3 import BgeM3Encoder
    from hadith_check.embed.constants import MODEL_TAG
    from hadith_check.search.pipeline import default_thresholds
    from hadith_check.search.retriever import HybridRetriever
    from hadith_check.search.service import CheckService

    engine = create_engine(settings.sqlalchemy_url(), pool_pre_ping=True)
    encoder = BgeM3Encoder(threads=settings.model_threads)
    retriever = HybridRetriever(engine, encoder, MODEL_TAG)
    return CheckService(engine, retriever, default_thresholds(), MODEL_TAG)


def get_backend(request: Request) -> CheckBackend:
    return request.app.state.backend  # type: ignore[no-any-return]


def create_app(
    settings: Settings | None = None,
    backend_factory: Callable[[Settings], CheckBackend] = _default_backend,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        t0 = time.perf_counter()
        app.state.backend = await run_in_threadpool(backend_factory, settings)
        app.state.slots = asyncio.Semaphore(settings.api_concurrency)
        log.info("api.ready", extra={"ms": round((time.perf_counter() - t0) * 1000)})
        yield

    app = FastAPI(title="Hadith Check internal API", version="0.1.0", lifespan=lifespan)

    def auth(authorization: Annotated[str | None, Header()] = None) -> None:
        token = settings.api_token.get_secret_value() if settings.api_token else ""
        if not token:
            return
        expected = f"Bearer {token}"
        if not authorization or not hmac.compare_digest(authorization, expected):
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz(request: Request) -> dict[str, str]:
        b: CheckBackend | None = getattr(request.app.state, "backend", None)
        if b is None:
            raise HTTPException(status_code=503, detail="not ready")
        try:
            ok = await run_in_threadpool(b.ready)
        except Exception:
            ok = False
        if not ok:
            raise HTTPException(status_code=503, detail="not ready")
        return {"status": "ready", "model": b.model}

    @app.post("/v1/check", dependencies=[Depends(auth)])
    async def v1_check(
        req: CheckRequest, request: Request, b: Annotated[CheckBackend, Depends(get_backend)]
    ) -> CheckResponse:
        t0 = time.perf_counter()
        async with request.app.state.slots:
            try:
                res = await asyncio.wait_for(
                    run_in_threadpool(b.check, req.text, req.lang), settings.text_timeout_seconds
                )
            except TimeoutError as exc:
                log.warning("check.timeout", extra={"ms": round((time.perf_counter() - t0) * 1000)})
                raise HTTPException(status_code=504, detail="timeout") from exc
        log.info(
            "check.done",
            extra={
                "ms": round((time.perf_counter() - t0) * 1000),
                "statuses": [s.status for s in res.segments],
            },
        )
        return res

    @app.get("/v1/hadith/{key}", dependencies=[Depends(auth)])
    async def v1_hadith(
        key: str, b: Annotated[CheckBackend, Depends(get_backend)], lang: LangCode = "en"
    ) -> HadithOut:
        h = await run_in_threadpool(b.hadith, key, lang)
        if h is None:
            raise HTTPException(status_code=404, detail="not found")
        return h

    return app
