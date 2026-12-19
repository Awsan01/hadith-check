import time

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from hadith_check.api.app import create_app
from hadith_check.api.backends import LocalBackend
from hadith_check.config import Settings
from hadith_check.schemas import CheckResponse, HadithOut, LangCode, SegmentOut


class StubBackend:
    model = "stub@1"

    def __init__(self, ready: bool = True, delay: float = 0.0) -> None:
        self._ready = ready
        self.delay = delay
        self.calls: list[tuple[str, str]] = []

    def check(self, message: str, lang: LangCode) -> CheckResponse:
        self.calls.append((message, lang))
        time.sleep(self.delay)
        return CheckResponse(
            segments=[SegmentOut(index=0, status="NOT_FOUND")], model=self.model, elapsed_ms=1.0
        )

    def check_image(self, data: bytes, lang: LangCode) -> CheckResponse:
        from hadith_check.ocr.image import ImageError

        self.calls.append((f"<{len(data)} bytes>", lang))
        if data.startswith(b"GIF"):
            raise ImageError("unsupported")
        time.sleep(self.delay)
        return CheckResponse(
            segments=[SegmentOut(index=0, status="NOT_FOUND")], model=self.model, elapsed_ms=1.0
        )

    def hadith(self, key: str, lang: LangCode) -> HadithOut | None:
        if key != "hadith-api:bukhari:1":
            return None
        return HadithOut(
            key=key,
            source="hadith-api",
            collection="bukhari",
            collection_name="Sahih al Bukhari",
            number="1",
            original=None,
        )

    def ready(self) -> bool:
        return self._ready


def _client(backend: StubBackend, **kw: object) -> TestClient:
    settings = Settings(**kw)  # type: ignore[arg-type]
    return TestClient(create_app(settings, backend_factory=lambda s: LocalBackend(backend, s)))


def test_health_and_ready() -> None:
    with _client(StubBackend()) as c:
        assert c.get("/healthz").json() == {"status": "ok"}
        r = c.get("/readyz")
        assert r.status_code == 200
        assert r.json()["model"] == "stub@1"
    with _client(StubBackend(ready=False)) as c:
        assert c.get("/readyz").status_code == 503


def test_check_validates_input() -> None:
    b = StubBackend()
    with _client(b) as c:
        assert c.post("/v1/check", json={"text": "", "lang": "ar"}).status_code == 422
        assert c.post("/v1/check", json={"text": "x" * 4001, "lang": "ar"}).status_code == 422
        assert c.post("/v1/check", json={"text": "نص", "lang": "fr"}).status_code == 422
        r = c.post("/v1/check", json={"text": "نص للفحص", "lang": "tr"})
        assert r.status_code == 200
        assert r.json()["segments"][0]["status"] == "NOT_FOUND"
    assert b.calls == [("نص للفحص", "tr")]


def test_check_timeout_returns_504() -> None:
    with _client(StubBackend(delay=0.5), text_timeout_seconds=0.05) as c:
        assert c.post("/v1/check", json={"text": "slow", "lang": "en"}).status_code == 504


def test_token_required_when_configured() -> None:
    with _client(StubBackend(), api_token=SecretStr("s3cret-test-value")) as c:
        assert c.post("/v1/check", json={"text": "a b", "lang": "en"}).status_code == 401
        bad = {"Authorization": "Bearer wrong"}
        assert (
            c.post("/v1/check", json={"text": "a b", "lang": "en"}, headers=bad).status_code == 401
        )
        ok = {"Authorization": "Bearer s3cret-test-value"}
        assert (
            c.post("/v1/check", json={"text": "a b", "lang": "en"}, headers=ok).status_code == 200
        )
        assert c.get("/healthz").status_code == 200  # health stays open


def test_hadith_lookup() -> None:
    with _client(StubBackend()) as c:
        assert c.get("/v1/hadith/hadith-api:bukhari:1?lang=tr").json()["number"] == "1"
        assert c.get("/v1/hadith/nope:1").status_code == 404


@pytest.mark.parametrize("path", ["/v1/check"])
def test_no_message_text_in_logs(path: str, caplog: pytest.LogCaptureFixture) -> None:
    secret = "UNIQUE-MESSAGE-TEXT-42"
    with caplog.at_level("DEBUG"), _client(StubBackend()) as c:
        c.post(path, json={"text": secret, "lang": "en"})
    assert all(
        secret not in r.getMessage() and secret not in str(r.__dict__) for r in caplog.records
    )


def test_check_image_endpoint() -> None:
    b = StubBackend()
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    with _client(b) as c:
        r = c.post("/v1/check-image", files={"image": ("x.png", png)}, data={"lang": "ar"})
        assert r.status_code == 200
        bad = c.post(
            "/v1/check-image", files={"image": ("x.gif", b"GIF89a....")}, data={"lang": "ar"}
        )
        assert bad.status_code == 415
        huge = c.post("/v1/check-image", files={"image": ("x.png", b"0" * (5 * 1024 * 1024 + 1))})
        assert huge.status_code == 413
    assert b.calls[0] == ("<108 bytes>", "ar")


def test_check_image_timeout() -> None:
    with _client(StubBackend(delay=0.5), image_timeout_seconds=0.05) as c:
        r = c.post("/v1/check-image", files={"image": ("x.png", b"\x89PNG\r\n\x1a\n")})
        assert r.status_code == 504


def test_metrics_count_statuses_and_outcomes() -> None:
    with _client(StubBackend()) as c:
        c.post("/v1/check", json={"text": "a b c", "lang": "en"})
        c.post("/v1/check-image", files={"image": ("x.gif", b"GIF89a....")})
        body = c.get("/metrics").text
    assert 'hadith_check_segments_total{kind="check",status="NOT_FOUND"} 1.0' in body
    assert 'hadith_check_requests_total{kind="check",outcome="ok"} 1.0' in body
    assert 'hadith_check_requests_total{kind="check_image",outcome="rejected"} 1.0' in body
    assert "hadith_check_seconds_bucket" in body


async def test_heartbeat_pings_only_when_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    import httpx

    from hadith_check.api import app as app_mod

    hits: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hits.append(str(request.url))
        return httpx.Response(200)

    real = httpx.AsyncClient

    def client(**kw: object) -> httpx.AsyncClient:
        return real(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(httpx, "AsyncClient", client)
    s = Settings(heartbeat_url="https://hc.example/ping", heartbeat_interval_seconds=0)
    ready = LocalBackend(StubBackend(ready=True), s)
    task = asyncio.create_task(app_mod._heartbeat(s, ready))
    await asyncio.sleep(0.05)
    task.cancel()
    assert hits
    assert hits[0] == "https://hc.example/ping"
    hits.clear()
    not_ready = LocalBackend(StubBackend(ready=False), s)
    task = asyncio.create_task(app_mod._heartbeat(s, not_ready))
    await asyncio.sleep(0.05)
    task.cancel()
    assert hits == []
