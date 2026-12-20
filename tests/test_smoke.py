import json

import httpx

from hadith_check.smoke import KNOWN_KEY, run_checks


def _api(found_key: str = KNOWN_KEY, nf_status: str = "NOT_FOUND") -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path in ("/healthz", "/readyz"):
            return httpx.Response(200, json={"status": "ok"})
        if path == "/v1/check":
            body = json.loads(request.content)
            if body["lang"] == "ar":
                seg = {"status": "FOUND", "matches": [{"hadiths": [{"key": found_key}]}]}
            elif body["lang"] == "tr":
                seg = {"status": "CLOSEST", "matches": []}
            else:
                seg = {"status": nf_status, "matches": []}
            return httpx.Response(200, json={"segments": [seg]})
        if path == "/v1/check-image":
            return httpx.Response(
                200, json={"segments": [], "ocr": {"text": "Actions are judged by intentions"}}
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_all_checks_pass() -> None:
    with httpx.Client(base_url="http://api", transport=_api()) as http:
        results = run_checks(http, wait_ready=1)
    assert [r["check"] for r in results if not r["ok"]] == []
    assert len(results) == 6


def test_failures_are_reported() -> None:
    with httpx.Client(
        base_url="http://api", transport=_api("hadith-api:muslim:1", "FOUND")
    ) as http:
        results = run_checks(http, wait_ready=1)
    failed = {r["check"]: r["problem"] for r in results if not r["ok"]}
    assert set(failed) == {"known_arabic_matched", "not_hadith_not_found"}
    assert "expected NOT_FOUND" in failed["not_hadith_not_found"]
