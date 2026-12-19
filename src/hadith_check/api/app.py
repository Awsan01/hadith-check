"""FastAPI app: /healthz, /readyz, /metrics, /v1/check, /v1/check-image, /v1/hadith/{key}.

The API is internal (only the bot calls it). It never logs message text.

(No ``from __future__ import annotations`` here: FastAPI resolves dependency
annotations at runtime.)
"""

import asyncio
import contextlib
import hmac
import inspect
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from hadith_check.api.backends import CheckBackend, LocalBackend, QueueBackend
from hadith_check.api.metrics import Metrics
from hadith_check.config import Settings, get_settings
from hadith_check.errors import CheckTimeoutError, ImageRejectedError
from hadith_check.schemas import MAX_IMAGE_BYTES, CheckRequest, CheckResponse, HadithOut, LangCode

__all__ = ["BackendFactory", "create_app", "default_backend"]

log = logging.getLogger("hadith_check.api")
BackendFactory = Callable[[Settings], CheckBackend | Awaitable[CheckBackend]]


async def default_backend(settings: Settings) -> CheckBackend:
    if settings.backend == "queue":
        return await QueueBackend.connect(settings)
    from hadith_check.search.factory import build_service

    service = await run_in_threadpool(build_service, settings)
    return LocalBackend(service, settings)


def get_backend(request: Request) -> CheckBackend:
    return request.app.state.backend  # type: ignore[no-any-return]


async def _heartbeat(settings: Settings, backend: CheckBackend) -> None:
    """Ping an external uptime monitor while the service is ready (long polling has
    no public URL to probe, so the service reports in instead)."""
    async with httpx.AsyncClient(timeout=10) as client:
        while True:
            try:
                if await backend.ready():
                    await client.get(settings.heartbeat_url)
            except Exception:
                log.warning("heartbeat.failed")
            await asyncio.sleep(settings.heartbeat_interval_seconds)


def create_app(
    settings: Settings | None = None, backend_factory: BackendFactory = default_backend
) -> FastAPI:
    settings = settings or get_settings()
    metrics = Metrics()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        t0 = time.perf_counter()
        made = backend_factory(settings)
        backend = await made if inspect.isawaitable(made) else made
        app.state.backend = backend
        beat = (
            asyncio.create_task(_heartbeat(settings, backend)) if settings.heartbeat_url else None
        )
        log.info("api.ready", extra={"ms": round((time.perf_counter() - t0) * 1000)})
        yield
        if beat:
            beat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await beat
        await backend.close()

    app = FastAPI(title="Hadith Check internal API", version="0.1.0", lifespan=lifespan)

    def auth(authorization: Annotated[str | None, Header()] = None) -> None:
        token = settings.api_token.get_secret_value() if settings.api_token else ""
        if not token:
            return
        expected = f"Bearer {token}"
        if not authorization or not hmac.compare_digest(authorization, expected):
            raise HTTPException(status_code=401, detail="unauthorized")

    async def run(kind: str, call: Awaitable[CheckResponse]) -> CheckResponse:
        t0 = time.perf_counter()
        try:
            res = await call
        except CheckTimeoutError as exc:
            metrics.requests.labels(kind, "timeout").inc()
            log.warning(f"{kind}.timeout", extra={"ms": round((time.perf_counter() - t0) * 1000)})
            raise HTTPException(status_code=504, detail="timeout") from exc
        except ImageRejectedError as exc:
            metrics.requests.labels(kind, "rejected").inc()
            code = {"too_large": 413, "unsupported": 415}.get(exc.code, 422)
            raise HTTPException(status_code=code, detail=exc.code) from exc
        except Exception:
            metrics.requests.labels(kind, "error").inc()
            log.exception(f"{kind}.error")
            raise
        elapsed = time.perf_counter() - t0
        metrics.requests.labels(kind, "ok").inc()
        metrics.latency.labels(kind).observe(elapsed)
        for seg in res.segments:
            metrics.segments.labels(kind, seg.status).inc()
        log.info(
            f"{kind}.done",
            extra={"ms": round(elapsed * 1000), "statuses": [s.status for s in res.segments]},
        )
        return res

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz(request: Request) -> dict[str, str]:
        b: CheckBackend | None = getattr(request.app.state, "backend", None)
        if b is None:
            raise HTTPException(status_code=503, detail="not ready")
        try:
            ok = await b.ready()
        except Exception:
            ok = False
        if not ok:
            raise HTTPException(status_code=503, detail="not ready")
        return {"status": "ready", "model": b.model}

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics_endpoint() -> PlainTextResponse:
        return PlainTextResponse(generate_latest(metrics.registry), media_type=CONTENT_TYPE_LATEST)

    @app.post("/v1/check", dependencies=[Depends(auth)])
    async def v1_check(
        req: CheckRequest, b: Annotated[CheckBackend, Depends(get_backend)]
    ) -> CheckResponse:
        return await run("check", b.check(req.text, req.lang))

    @app.post("/v1/check-image", dependencies=[Depends(auth)])
    async def v1_check_image(
        b: Annotated[CheckBackend, Depends(get_backend)],
        image: Annotated[UploadFile, File()],
        lang: Annotated[LangCode, Form()] = "en",
    ) -> CheckResponse:
        """OCR + check. The image is read into memory and never written to disk here."""
        data = await image.read(MAX_IMAGE_BYTES + 1)
        await image.close()
        if len(data) > MAX_IMAGE_BYTES:
            metrics.requests.labels("check_image", "rejected").inc()
            raise HTTPException(status_code=413, detail="too_large")
        try:
            return await run("check_image", b.check_image(data, lang))
        finally:
            del data

    @app.get("/v1/hadith/{key}", dependencies=[Depends(auth)])
    async def v1_hadith(
        key: str, b: Annotated[CheckBackend, Depends(get_backend)], lang: LangCode = "en"
    ) -> HadithOut:
        h = await b.hadith(key, lang)
        if h is None:
            raise HTTPException(status_code=404, detail="not found")
        return h

    return app
