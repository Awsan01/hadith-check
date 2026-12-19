"""Load test for the internal API.

Replays test-set texts (and optionally rendered images) against /v1/check and
/v1/check-image with N concurrent clients for a fixed duration, then reports throughput,
latency percentiles and error rates per kind.

Usage:
  API_TOKEN=... uv run python scripts/loadtest.py --url http://127.0.0.1:8000 \
      --concurrency 4 --duration 120 --image-share 0.2 --out eval/reports/load.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import time
from collections import defaultdict
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def load_inputs() -> tuple[list[tuple[str, str]], list[tuple[Path, str]]]:
    texts = []
    for line in (ROOT / "eval/datasets/synthetic_test.jsonl").read_text("utf-8").splitlines():
        d = json.loads(line)
        texts.append((d["input_text"], d["lang"]))
    images = []
    ocr = ROOT / "eval/datasets/ocr_test.jsonl"
    for line in ocr.read_text("utf-8").splitlines():
        d = json.loads(line)
        p = ROOT / d["image_path"]
        if p.exists():
            images.append((p, d["lang"]))
    return texts, images


async def client_loop(
    http: httpx.AsyncClient,
    deadline: float,
    texts: list[tuple[str, str]],
    images: list[tuple[Path, str]],
    image_share: float,
    rng: random.Random,
    results: dict[str, list[tuple[float, int]]],
) -> None:
    while time.monotonic() < deadline:
        if images and rng.random() < image_share:
            path, lang = rng.choice(images)
            kind = "image"
            t0 = time.perf_counter()
            try:
                r = await http.post(
                    "/v1/check-image",
                    files={"image": (path.name, path.read_bytes())},
                    data={"lang": lang},
                )
                code = r.status_code
            except httpx.HTTPError:
                code = 0
        else:
            text, lang = rng.choice(texts)
            kind = "text"
            t0 = time.perf_counter()
            try:
                r = await http.post("/v1/check", json={"text": text, "lang": lang})
                code = r.status_code
            except httpx.HTTPError:
                code = 0
        results[kind].append(((time.perf_counter() - t0) * 1000, code))


def summarize(results: dict[str, list[tuple[float, int]]], duration: float) -> dict[str, object]:
    out: dict[str, object] = {}
    for kind, rows in results.items():
        lat = np.array([ms for ms, code in rows if code == 200]) if rows else np.array([])
        codes: dict[str, int] = defaultdict(int)
        for _, code in rows:
            codes[str(code)] += 1
        out[kind] = {
            "requests": len(rows),
            "rps": round(len(rows) / duration, 2),
            "ok": codes.get("200", 0),
            "error_rate": round(1 - codes.get("200", 0) / len(rows), 4) if rows else None,
            "status_codes": dict(codes),
            "p50_ms": round(float(np.percentile(lat, 50)), 1) if lat.size else None,
            "p95_ms": round(float(np.percentile(lat, 95)), 1) if lat.size else None,
            "p99_ms": round(float(np.percentile(lat, 99)), 1) if lat.size else None,
        }
    return out


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--duration", type=float, default=60.0)
    p.add_argument("--image-share", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    texts, images = load_inputs()
    token = os.environ.get("API_TOKEN", "")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    results: dict[str, list[tuple[float, int]]] = defaultdict(list)
    async with httpx.AsyncClient(base_url=args.url, headers=headers, timeout=30) as http:
        deadline = time.monotonic() + args.duration
        await asyncio.gather(
            *(
                client_loop(
                    http,
                    deadline,
                    texts,
                    images,
                    args.image_share,
                    random.Random(args.seed + i),
                    results,
                )
                for i in range(args.concurrency)
            )
        )
    summary = {
        "url": args.url,
        "concurrency": args.concurrency,
        "duration_s": args.duration,
        "image_share": args.image_share,
        "results": summarize(results, args.duration),
    }
    print(json.dumps(summary, indent=2))
    if args.out:
        args.out.write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
