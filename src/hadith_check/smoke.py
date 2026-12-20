"""Post-deploy smoke test: ``python -m hadith_check.smoke [--url URL]``.

Runs inside the api container (``docker compose exec -T api python -m hadith_check.smoke``)
and exits non-zero if any check fails. Fixtures are fixed public texts; nothing is
logged except pass/fail.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from typing import Any

import httpx

__all__ = ["main", "run_checks"]

KNOWN_AR = "إنما الأعمال بالنيات وإنما لكل امرئ ما نوى"
KNOWN_KEY = "hadith-api:bukhari:1"
# Verbatim from the published Turkish translation of Bukhari 1 (hadith-api tur-bukhari).
KNOWN_TR = "Ameller niyetlere göredir ve herkes için niyet ettiğinin karşılığı vardır."
NOT_HADITH = "Happy Friday everyone, have a wonderful weekend and drink enough water"


def _png_with_text(text: str) -> bytes:
    import cv2
    import numpy as np

    img = np.full((140, 1100, 3), 255, np.uint8)
    cv2.putText(img, text, (20, 90), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 0), 3, cv2.LINE_AA)
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise RuntimeError("could not encode PNG")
    return buf.tobytes()


def run_checks(http: httpx.Client, wait_ready: float = 120.0) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    def check(name: str, fn: Callable[[], str | None]) -> None:
        t0 = time.perf_counter()
        try:
            problem = fn()
        except Exception as exc:
            problem = f"{type(exc).__name__}: {exc}"
        results.append(
            {
                "check": name,
                "ok": problem is None,
                "ms": round((time.perf_counter() - t0) * 1000),
                **({"problem": problem} if problem else {}),
            }
        )

    def healthz() -> str | None:
        r = http.get("/healthz")
        return None if r.status_code == 200 else f"HTTP {r.status_code}"

    def readyz() -> str | None:
        deadline = time.monotonic() + wait_ready
        while True:
            r = http.get("/readyz")
            if r.status_code == 200:
                return None
            if time.monotonic() > deadline:
                return f"not ready after {wait_ready:.0f}s (HTTP {r.status_code})"
            time.sleep(3)

    def known_arabic() -> str | None:
        # This hadith is in several collections with slightly different wording, so the
        # conservative decision may answer CLOSEST; Bukhari 1 must be among the matches.
        r = http.post("/v1/check", json={"text": KNOWN_AR, "lang": "ar"})
        r.raise_for_status()
        seg = r.json()["segments"][0]
        if seg["status"] not in ("FOUND", "CLOSEST"):
            return f"expected a match, got {seg['status']}"
        keys = {h["key"] for m in seg["matches"] for h in m["hadiths"]}
        return None if KNOWN_KEY in keys else f"{KNOWN_KEY} not among {sorted(keys)}"

    def known_turkish() -> str | None:
        r = http.post("/v1/check", json={"text": KNOWN_TR, "lang": "tr"})
        r.raise_for_status()
        status = r.json()["segments"][0]["status"]
        return None if status in ("FOUND", "CLOSEST") else f"expected a match, got {status}"

    def not_hadith() -> str | None:
        r = http.post("/v1/check", json={"text": NOT_HADITH, "lang": "en"})
        r.raise_for_status()
        status = r.json()["segments"][0]["status"]
        return None if status == "NOT_FOUND" else f"expected NOT_FOUND, got {status}"

    def image() -> str | None:
        png = _png_with_text("Actions are judged by intentions")
        r = http.post("/v1/check-image", files={"image": ("s.png", png)}, data={"lang": "en"})
        r.raise_for_status()
        text = (r.json().get("ocr") or {}).get("text", "")
        return None if "intentions" in text.lower() else "OCR did not read the test image"

    check("healthz", healthz)
    check("readyz", readyz)
    check("known_arabic_matched", known_arabic)
    check("known_turkish_matched", known_turkish)
    check("not_hadith_not_found", not_hadith)
    check("image_ocr_roundtrip", image)
    return results


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="hadith-check-smoke")
    p.add_argument("--url", default=os.environ.get("SMOKE_API_URL", "http://127.0.0.1:8000"))
    p.add_argument("--wait-ready", type=float, default=120.0)
    args = p.parse_args(argv)
    token = os.environ.get("API_TOKEN", "")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with httpx.Client(base_url=args.url, headers=headers, timeout=30) as http:
        results = run_checks(http, args.wait_ready)
    print(json.dumps(results, indent=2))
    failed = [r["check"] for r in results if not r["ok"]]
    print("SMOKE OK" if not failed else f"SMOKE FAILED: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
