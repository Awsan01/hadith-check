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

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool

from hadith_check.config import Settings, get_settings
from hadith_check.ocr.engine import OcrTimeoutError
from hadith_check.ocr.image import MAX_IMAGE_BYTES, ImageError
from hadith_check.schemas import CheckRequest, CheckResponse, HadithOut, LangCode

__all__ = ["CheckBackend", "create_app"]

log = logging.getLogger("hadith_check.api")


class CheckBackend(Protocol):
    model: str

    def check(self, message: str, lang: LangCode) -> CheckResponse: ...
    def check_image(self, data: bytes, lang: LangCode) -> CheckResponse: ...
    def hadith(self, key: str, lang: LangCode) -> HadithOut | None: ...
    def ready(self) -> bool: ...


def _default_backend(settings: Settings) -> CheckBackend:
    """Production backend: PostgreSQL + bge-m3 (loads the model, ~2 GB RAM)."""
    from sqlalchemy import create_engine

    from hadith_check.embed.bge_m3 import BgeM3Encoder
    from hadith_check.embed.constants import MODEL_TAG
    from hadith_check.ocr.engine import TesseractEngine
    from hadith_check.search.pipeline import default_thresholds
    from hadith_check.search.retriever import HybridRetriever
    from hadith_check.search.service import CheckService

    engine = create_engine(settings.sqlalchemy_url(), pool_pre_ping=True)
    encoder = BgeM3Encoder(threads=settings.model_threads)
    retriever = HybridRetriever(engine, encoder, MODEL_TAG)
    ocr = TesseractEngine(timeout=settings.image_timeout_seconds)
    return CheckService(engine, retriever, default_thresholds(), MODEL_TAG, ocr=ocr)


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

    @app.post("/v1/check-image", dependencies=[Depends(auth)])
    async def v1_check_image(
        request: Request,
        b: Annotated[CheckBackend, Depends(get_backend)],
        image: Annotated[UploadFile, File()],
        lang: Annotated[LangCode, Form()] = "en",
    ) -> CheckResponse:
        """OCR + check. The image is read into memory, never written to disk."""
        t0 = time.perf_counter()
        data = await image.read(MAX_IMAGE_BYTES + 1)
        await image.close()
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="too_large")
        async with request.app.state.slots:
            try:
                res = await asyncio.wait_for(
                    run_in_threadpool(b.check_image, data, lang), settings.image_timeout_seconds
                )
            except ImageError as exc:
                code = 413 if exc.code == "too_large" else 415 if exc.code == "unsupported" else 422
                raise HTTPException(status_code=code, detail=exc.code) from exc
            except (TimeoutError, OcrTimeoutError) as exc:
                ms = round((time.perf_counter() - t0) * 1000)
                log.warning("check_image.timeout", extra={"ms": ms})
                raise HTTPException(status_code=504, detail="timeout") from exc
            finally:
                del data
        log.info(
            "check_image.done",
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
