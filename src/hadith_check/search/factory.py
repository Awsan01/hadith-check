"""Build the production check service (PostgreSQL + bge-m3 + Tesseract)."""

from __future__ import annotations

from hadith_check.config import Settings
from hadith_check.search.service import CheckService

__all__ = ["build_service"]


def build_service(settings: Settings) -> CheckService:
    """Loads the model (~2 GB RAM, a few seconds); call once per process."""
    from sqlalchemy import create_engine

    from hadith_check.embed.bge_m3 import BgeM3Encoder
    from hadith_check.embed.constants import MODEL_TAG
    from hadith_check.ocr.engine import TesseractEngine
    from hadith_check.search.pipeline import default_thresholds
    from hadith_check.search.retriever import HybridRetriever

    engine = create_engine(settings.sqlalchemy_url(), pool_pre_ping=True)
    encoder = BgeM3Encoder(threads=settings.model_threads)
    reranker = None
    if settings.reranker_enabled:
        from hadith_check.embed.reranker import BgeReranker

        reranker = BgeReranker()
    retriever = HybridRetriever(
        engine, encoder, MODEL_TAG, reranker=reranker, variant_aware=settings.variant_aware
    )
    ocr = TesseractEngine(timeout=settings.image_timeout_seconds)
    return CheckService(
        engine,
        retriever,
        default_thresholds(),
        MODEL_TAG,
        ocr=ocr,
        split_merged=settings.split_merged,
    )
