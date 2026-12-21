"""Check service: message -> segments -> retrieval -> decision -> display details."""

from __future__ import annotations

import time

from sqlalchemy import Engine, text

from hadith_check.core.decision import Thresholds
from hadith_check.ocr.engine import OcrEngine, is_low_confidence
from hadith_check.ocr.image import decode_image
from hadith_check.schemas import (
    MAX_TEXT_CHARS,
    CheckResponse,
    HadithOut,
    LangCode,
    MatchOut,
    OcrOut,
    SegmentOut,
)
from hadith_check.search.details import load_hadiths
from hadith_check.search.pipeline import check
from hadith_check.search.retriever import HybridRetriever

__all__ = ["CheckService"]


class CheckService:
    def __init__(
        self,
        engine: Engine,
        retriever: HybridRetriever,
        thresholds: Thresholds,
        model: str,
        ocr: OcrEngine | None = None,
        split_merged: bool = False,
    ) -> None:
        self.engine = engine
        self.ocr = ocr
        self.split_merged = split_merged
        self.retriever = retriever
        self.thresholds = thresholds
        self.model = model

    def check(self, message: str, lang: LangCode) -> CheckResponse:
        t0 = time.perf_counter()
        results = check(self.retriever, message, self.thresholds, split_merged=self.split_merged)
        decided = [c for r in results for c in (*r.decision.candidates, *r.decision.similar)]
        prefer = {c.cluster_id: c.hadith_ids for c in decided}
        with self.engine.connect() as conn:
            clusters, _ = load_hadiths(conn, lang, cluster_ids=prefer, prefer=prefer)
        segments = []
        for i, r in enumerate(results):
            matches = [
                MatchOut(
                    cluster_id=c.cluster_id,
                    hadiths=clusters.get(c.cluster_id, []),
                    dense=round(c.dense, 4),
                    lexical=round(c.lexical, 4),
                )
                for c in r.decision.candidates
                if clusters.get(c.cluster_id)
            ]
            if matches and matches[0].cluster_id == r.decision.candidates[0].cluster_id:
                # Near-identical wordings of the best match, each listed on its own.
                matches[0].similar = [
                    h for c in r.decision.similar for h in clusters.get(c.cluster_id, [])
                ]
            # A decision whose hadiths cannot be loaded is reported as NOT_FOUND, never
            # as a match without its text.
            status = r.decision.status.value if matches else "NOT_FOUND"
            segments.append(SegmentOut(index=i, status=status, matches=matches))  # type: ignore[arg-type]
        return CheckResponse(
            segments=segments,
            model=self.model,
            elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
        )

    def check_image(self, data: bytes, lang: LangCode) -> CheckResponse:
        """OCR an image in memory, then check the text read from it.

        Raises ``hadith_check.ocr.image.ImageError`` for rejected images and
        ``hadith_check.ocr.engine.OcrTimeoutError`` when OCR takes too long.
        """
        t0 = time.perf_counter()
        image = decode_image(data)  # validate before anything else
        if self.ocr is None:
            raise RuntimeError("no OCR engine configured")
        result = self.ocr.recognize(image)
        ocr = OcrOut(
            text=result.text[:MAX_TEXT_CHARS],
            confidence=round(result.confidence, 1),
            engine=result.engine,
            langs=result.langs,
            low_confidence=is_low_confidence(result),
        )
        if not ocr.text.strip() or ocr.low_confidence:
            # Nothing readable, or read too unreliably to search: the reply shows what
            # was read and asks for the text instead of answering from a misreading.
            ms = round((time.perf_counter() - t0) * 1000, 1)
            return CheckResponse(segments=[], model=self.model, elapsed_ms=ms, ocr=ocr)
        resp = self.check(ocr.text, lang)
        resp.ocr = ocr
        resp.elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        return resp

    def ready(self) -> bool:
        """True when the index for this model is loaded."""
        with self.engine.connect() as conn:
            n = conn.execute(
                text("SELECT count(*) FROM text_chunks WHERE model = :m"), {"m": self.model}
            ).scalar_one()
        return int(n) > 0

    def hadith(self, key: str, lang: LangCode) -> HadithOut | None:
        with self.engine.connect() as conn:
            _, by_key = load_hadiths(conn, lang, keys=[key])
        return by_key.get(key)
