"""CheckService end to end on the fixture corpus (fake encoder, real PostgreSQL)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from hadith_check.api.app import create_app
from hadith_check.api.backends import LocalBackend
from hadith_check.config import Settings
from hadith_check.core.decision import Thresholds
from hadith_check.ocr.engine import OcrResult
from hadith_check.search.retriever import HybridRetriever
from hadith_check.search.service import CheckService
from tests.integration.conftest import MODEL, FakeEncoder

pytestmark = pytest.mark.db
FX = Path(__file__).resolve().parents[1] / "fixtures"
TH = Thresholds(
    found_lexical=0.8, found_dense=0.99, found_margin=0.1, closest_dense=0.9, closest_lexical=0.7
)


@pytest.fixture(scope="module")
def service(indexed_engine: Engine) -> CheckService:
    r = HybridRetriever(indexed_engine, FakeEncoder(), MODEL)
    return CheckService(indexed_engine, r, TH, MODEL)


def _raw(edition: str, n: int) -> dict[str, object]:
    data = json.loads((FX / f"hadith-api/editions/{edition}.json").read_text("utf-8"))
    found: dict[str, object] = next(h for h in data["hadiths"] if h["hadithnumber"] == n)
    return found


def test_found_returns_verbatim_text_grades_and_translation(service: CheckService) -> None:
    res = service.check("كان إذا أراد البراز انطلق حتى لا يراه أحد", "tr")
    seg = res.segments[0]
    assert seg.status == "FOUND"
    h = seg.matches[0].hadiths[0]
    assert h.key == "hadith-api:abudawud:2"
    assert h.original is not None
    assert h.original.text == _raw("ara-abudawud", 2)["text"]  # verbatim, diacritics kept
    assert h.original.credit.license == "Unlicense"
    assert h.original.link is not None
    assert h.original.link.endswith("/editions/ara-abudawud/2.json")
    graders = [(g.grader, g.grade) for g in h.grades]
    assert ("Zubair Ali Zai", "Daif") in graders  # differing graders are all shown
    assert len(graders) == 4
    assert h.translation is not None
    assert h.translation.lang == "tr"
    assert h.translation.text == _raw("tur-abudawud", 2)["text"]
    assert h.translation.translator is None  # not stated by the source


def test_arabic_user_gets_no_translation(service: CheckService) -> None:
    res = service.check("كان إذا أراد البراز انطلق حتى لا يراه أحد", "ar")
    assert res.segments[0].matches[0].hadiths[0].translation is None


def test_bukhari_has_no_grade(service: CheckService) -> None:
    res = service.check("إنما الأعمال بالنيات وإنما لكل امرئ ما نوى", "en")
    h = res.segments[0].matches[0].hadiths[0]
    assert h.collection == "bukhari"
    assert h.grades == []
    assert h.translation is not None
    assert h.translation.translator == "Muhsin Khan"


def test_hadeethenc_details(service: CheckService) -> None:
    h = service.hadith("hadeethenc:2962", "en")
    assert h is not None
    assert h.original is not None
    assert h.original.takhrij == "متفق عليه"
    assert h.original.credit.version == "v1.8.0"
    assert h.translation is not None
    assert h.translation.credit.version == "v1.25.0"
    assert h.translation.link == "https://hadeethenc.com/en/browse/hadith/2962"
    assert [g.edition for g in h.grades] == ["hadeethenc-en"]  # user's language
    assert service.hadith("hadeethenc:2962", "ar").grades[0].grade == "صحيح"  # type: ignore[union-attr]


def test_not_found(service: CheckService) -> None:
    res = service.check("The weather is lovely today, shall we go for a walk?", "en")
    assert [s.status for s in res.segments] == ["NOT_FOUND"]
    assert res.segments[0].matches == []


def test_api_end_to_end(service: CheckService) -> None:
    app = create_app(Settings(), backend_factory=lambda s: LocalBackend(service, s))
    with TestClient(app) as c:
        assert c.get("/readyz").status_code == 200
        r = c.post(
            "/v1/check", json={"text": "إنما الأعمال بالنيات وإنما لكل امرئ ما نوى", "lang": "en"}
        )
        assert r.status_code == 200
        assert r.json()["segments"][0]["matches"][0]["hadiths"][0]["key"] == "hadith-api:bukhari:1"


class FakeOcr:
    name = "fake"

    def __init__(self, text: str, confidence: float = 90.0) -> None:
        self.text = text
        self.confidence = confidence

    def recognize(self, image: object) -> OcrResult:
        return OcrResult(self.text, self.confidence, "fake", "ara")


def _png() -> bytes:
    import cv2
    import numpy as np

    return cv2.imencode(".png", np.full((10, 10, 3), 255, np.uint8))[1].tobytes()


def test_check_image_uses_ocr_text(indexed_engine: Engine) -> None:
    r = HybridRetriever(indexed_engine, FakeEncoder(), MODEL)
    svc = CheckService(
        indexed_engine, r, TH, MODEL, ocr=FakeOcr("إنما الأعمال بالنيات وإنما لكل امرئ ما نوى")
    )
    res = svc.check_image(_png(), "en")
    assert res.ocr is not None
    assert res.ocr.engine == "fake"
    assert res.segments[0].status == "FOUND"
    empty = CheckService(indexed_engine, r, TH, MODEL, ocr=FakeOcr("  ")).check_image(_png(), "en")
    assert empty.segments == []
    assert empty.ocr is not None


def test_low_confidence_ocr_is_shown_not_searched(
    indexed_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hadith_check.ocr.engine as engine_mod

    monkeypatch.setattr(engine_mod, "LOW_CONFIDENCE", {"ara": 60.0})
    r = HybridRetriever(indexed_engine, FakeEncoder(), MODEL)
    text = "إنما الأعمال بالنيات وإنما لكل امرئ ما نوى"
    low = CheckService(indexed_engine, r, TH, MODEL, ocr=FakeOcr(text, 41.0)).check_image(
        _png(), "en"
    )
    assert low.segments == []  # not searched
    assert low.ocr is not None
    assert low.ocr.low_confidence
    assert low.ocr.text == text  # shown back to the user
    ok = CheckService(indexed_engine, r, TH, MODEL, ocr=FakeOcr(text, 75.0)).check_image(
        _png(), "en"
    )
    assert ok.ocr is not None
    assert not ok.ocr.low_confidence
    assert ok.segments[0].status == "FOUND"


def test_similar_wording_is_attached_to_the_found_match(indexed_engine: Engine) -> None:
    from sqlalchemy import text as sql

    from hadith_check.core.decision import Candidate
    from hadith_check.search.retriever import SearchResult

    with indexed_engine.connect() as conn:
        cid: dict[str, int] = dict(
            conn.execute(
                sql("SELECT key, cluster_id FROM hadiths WHERE key = ANY(:k)"),
                {"k": ["hadith-api:bukhari:1", "hadith-api:abudawud:2"]},
            ).all()
        )

    class Stub:
        def search(self, query: str, exclude_clusters: object = ()) -> SearchResult:
            return SearchResult(
                [
                    Candidate(cid["hadith-api:bukhari:1"], [], lexical=0.9),
                    Candidate(cid["hadith-api:abudawud:2"], [], lexical=0.85, similar_to_top=0.97),
                ]
            )

    th = Thresholds(model={"bias": 10.0}, found_prob=0.5, closest_prob=0.1, similar_min=0.9)
    svc = CheckService(indexed_engine, Stub(), th, MODEL)  # type: ignore[arg-type]
    seg = svc.check("نص", "en").segments[0]
    assert seg.status == "FOUND"
    assert [h.key for h in seg.matches[0].hadiths] == ["hadith-api:bukhari:1"]
    assert [h.key for h in seg.matches[0].similar] == ["hadith-api:abudawud:2"]
