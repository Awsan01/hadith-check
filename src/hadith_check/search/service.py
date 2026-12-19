"""Check service: message -> segments -> retrieval -> decision -> display details."""

from __future__ import annotations

import time

from sqlalchemy import Engine, text

from hadith_check.core.decision import Thresholds
from hadith_check.schemas import CheckResponse, HadithOut, LangCode, MatchOut, SegmentOut
from hadith_check.search.details import load_hadiths
from hadith_check.search.pipeline import check
from hadith_check.search.retriever import HybridRetriever

__all__ = ["CheckService"]


class CheckService:
    def __init__(
        self, engine: Engine, retriever: HybridRetriever, thresholds: Thresholds, model: str
    ) -> None:
        self.engine = engine
        self.retriever = retriever
        self.thresholds = thresholds
        self.model = model

    def check(self, message: str, lang: LangCode) -> CheckResponse:
        t0 = time.perf_counter()
        results = check(self.retriever, message, self.thresholds)
        decided = [c for r in results for c in r.decision.candidates]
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
            # A decision whose hadiths cannot be loaded is reported as NOT_FOUND, never
            # as a match without its text.
            status = r.decision.status.value if matches else "NOT_FOUND"
            segments.append(SegmentOut(index=i, status=status, matches=matches))  # type: ignore[arg-type]
        return CheckResponse(
            segments=segments,
            model=self.model,
            elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
        )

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
