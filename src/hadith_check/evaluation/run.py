"""Evaluation runner: ``python -m hadith_check.evaluation.run {generate,eval}``.

generate  build eval/datasets/synthetic_{dev,test}.jsonl and heldout_keys.json
eval      search dev and test, calibrate thresholds on dev, apply them to test, and
          write eval/reports/<date>.md and .json (thresholds also go to the package)
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from sqlalchemy import Engine, create_engine, text

from hadith_check.config import get_settings
from hadith_check.core.decision import Candidate, Thresholds, decide, margin
from hadith_check.core.segment import segment
from hadith_check.evaluation.calibrate import SegmentFeatures, calibrate
from hadith_check.evaluation.datasets import EvalItem, read_jsonl, write_jsonl
from hadith_check.evaluation.generate import GenConfig, generate, load_corpus
from hadith_check.evaluation.metrics import (
    ItemOutcome,
    SegmentOutcome,
    summarize,
    summarize_groups,
)
from hadith_check.search.retriever import HybridRetriever

ROOT = Path(__file__).resolve().parents[3]
DATASETS = ROOT / "eval" / "datasets"
REPORTS = ROOT / "eval" / "reports"
THRESHOLDS = ROOT / "src" / "hadith_check" / "search" / "thresholds.json"
EVAL_THREADS = 2  # the latency gate is defined on 2 vCPU

GATES = {
    "recall@5_ar_exact_partial": 0.90,
    "found_precision": 0.95,
    "latency_p95_text_ms": 3000.0,
}


@dataclass(slots=True)
class Searched:
    item: EvalItem
    segments: list[tuple[str, list[Candidate]]]
    latency_ms: float
    timings: list[dict[str, float]]


def _clusters_of(engine: Engine, keys: set[str]) -> dict[str, int]:
    if not keys:
        return {}
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT key, cluster_id FROM hadiths WHERE key = ANY(:k)"), {"k": list(keys)}
        )
        return {k: int(c) for k, c in rows}


def _load_split(split: str) -> list[EvalItem]:
    items = read_jsonl(DATASETS / f"synthetic_{split}.jsonl")
    nh = read_jsonl(DATASETS / "not_hadith.jsonl")
    # not_hadith: every third item goes to dev, the rest to test.
    items += [x for i, x in enumerate(nh) if (i % 3 == 0) == (split == "dev")]
    return items


def search_items(
    retriever: HybridRetriever, items: list[EvalItem], exclude: set[int], label: str
) -> list[Searched]:
    out: list[Searched] = []
    t_start = time.time()
    for i, it in enumerate(items, start=1):
        t0 = time.perf_counter()
        segs = []
        timings = []
        for seg in segment(it.input_text or ""):
            res = retriever.search(seg, exclude_clusters=exclude)
            segs.append((seg, res.candidates))
            timings.append(res.timings_ms)
        out.append(Searched(it, segs, (time.perf_counter() - t0) * 1000, timings))
        if i % 100 == 0 or i == len(items):
            rate = i / (time.time() - t_start)
            print(f"[{label}] {i}/{len(items)} ({rate:.1f}/s)", flush=True)
    return out


def _features(s: Searched, gold: set[int]) -> list[SegmentFeatures]:
    feats = []
    for _, cands in s.segments:
        top = cands[0] if cands else None
        feats.append(
            SegmentFeatures(
                lexical=top.lexical if top else 0.0,
                dense=top.dense if top else 0.0,
                margin=margin(cands),
                top_correct=bool(top and top.cluster_id in gold),
                negative=s.item.is_negative,
            )
        )
    return feats


def _outcomes(
    searched: list[Searched], gold_map: dict[str, int], th: Thresholds
) -> list[ItemOutcome]:
    outs = []
    for s in searched:
        gold = {gold_map[k] for k in s.item.gold_hadith_ids if k in gold_map}
        o = ItemOutcome(
            item_id=s.item.id,
            match_type=s.item.match_type.value,
            lang=s.item.lang,
            negative=s.item.is_negative,
            gold_clusters=gold,
            latency_ms=s.latency_ms,
        )
        for _, cands in s.segments:
            d = decide(cands, th)
            o.segments.append(
                SegmentOutcome(
                    status=d.status.value,
                    ranked_clusters=[c.cluster_id for c in cands[:10]],
                    decided_clusters=[c.cluster_id for c in d.candidates],
                )
            )
        outs.append(o)
    return outs


def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            cwd=ROOT,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _fmt(v: object) -> str:
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:.0f}" if v >= 10 else f"{v:.3f}"
    return str(v)


_COLS = [
    "items",
    "recall@1",
    "recall@5",
    "recall@10",
    "mrr",
    "found_precision",
    "coverage",
    "closest_rate",
    "not_found_accuracy",
    "latency_p50_ms",
    "latency_p95_ms",
]


def _table(rows: dict[str, dict[str, float | int | None]], first: str) -> str:
    head = f"| {first} | " + " | ".join(_COLS) + " |"
    sep = "|---" * (len(_COLS) + 1) + "|"
    body = [f"| {k} | " + " | ".join(_fmt(r.get(c)) for c in _COLS) + " |" for k, r in rows.items()]
    return "\n".join([head, sep, *body])


def cmd_generate(engine: Engine) -> None:
    corpus = load_corpus(engine)
    sets, heldout = generate(engine, corpus, GenConfig())
    DATASETS.mkdir(parents=True, exist_ok=True)
    for split, items in sets.items():
        n = write_jsonl(DATASETS / f"synthetic_{split}.jsonl", items)
        print(f"wrote {n} items to synthetic_{split}.jsonl")
    (DATASETS / "heldout_keys.json").write_text(json.dumps(heldout, indent=0) + "\n")
    print(f"held out {len(heldout)} hadiths")


def cmd_eval(engine: Engine, model: str, threads: int) -> None:
    import torch

    from hadith_check.embed.bge_m3 import BgeM3Encoder

    torch.set_num_threads(threads)
    retriever = HybridRetriever(engine, BgeM3Encoder(threads=threads), model)
    heldout_keys = set(json.loads((DATASETS / "heldout_keys.json").read_text()))
    dev, test = _load_split("dev"), _load_split("test")
    all_gold = {k for it in dev + test for k in it.gold_hadith_ids}
    gold_map = _clusters_of(engine, all_gold)
    exclude = set(_clusters_of(engine, heldout_keys).values())

    retriever.search("warm up")  # load caches before timing
    dev_s = search_items(retriever, dev, exclude, "dev")
    feats = [
        f
        for s in dev_s
        for f in _features(s, {gold_map[k] for k in s.item.gold_hadith_ids if k in gold_map})
    ]
    th, cal = calibrate(feats)
    payload = {**th.to_dict(), "calibration": cal, "model": model, "calibrated_on": "dev"}
    THRESHOLDS.write_text(json.dumps(payload, indent=2) + "\n")

    test_s = search_items(retriever, test, exclude, "test")
    outs = _outcomes(test_s, gold_map, th)
    overall = summarize(outs)
    groups = summarize_groups(outs)
    ar_ep = [o for o in outs if o.lang == "ar" and o.match_type in ("exact", "partial")]
    gate_vals = {
        "recall@5_ar_exact_partial": summarize(ar_ep)["recall@5"],
        "found_precision": overall["found_precision"],
        "latency_p95_text_ms": overall["latency_p95_ms"],
    }
    gates = {
        k: {
            "value": v,
            "threshold": GATES[k],
            "pass": v is not None and (v <= GATES[k] if k.startswith("latency") else v >= GATES[k]),
        }
        for k, v in gate_vals.items()
    }
    stage = {
        name: {
            "p50": float(np.percentile([t[name] for s in test_s for t in s.timings], 50)),
            "p95": float(np.percentile([t[name] for s in test_s for t in s.timings], 95)),
        }
        for name in ("encode", "dense", "sparse", "lexical", "total")
    }
    with engine.connect() as conn:
        corpus = {
            str(r[0]): int(r[1])
            for r in conn.execute(
                text(
                    "SELECT 'hadiths', count(*) FROM hadiths UNION ALL "
                    "SELECT 'texts', count(*) FROM hadith_texts UNION ALL "
                    "SELECT 'chunks', count(*) FROM text_chunks WHERE model = :m"
                ),
                {"m": model},
            )
        }
    now = datetime.now(UTC)
    report = {
        "date": now.isoformat(timespec="seconds"),
        "commit": _git_commit(),
        "model": model,
        "corpus": {k: int(v) for k, v in corpus.items()},
        "datasets": {"dev": len(dev), "test": len(test), "heldout_hadiths": len(heldout_keys)},
        "environment": {
            "cpu": platform.processor() or platform.machine(),
            "cpus_visible": os.cpu_count(),
            "torch_threads": threads,
            "python": platform.python_version(),
        },
        "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
        "thresholds": th.to_dict(),
        "calibration": cal,
        "gates": gates,
        "test": {"overall": overall, **groups},
        "stage_latency_ms": stage,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    stem = now.strftime("%Y-%m-%d")
    (REPORTS / f"{stem}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    (REPORTS / f"{stem}.md").write_text(render_markdown(report))
    print(json.dumps(gates, indent=2))


def render_markdown(r: dict) -> str:  # type: ignore[type-arg]
    g = r["gates"]
    gate_rows = "\n".join(
        f"| {k} | {_fmt(v['value'])} | {'≤' if k.startswith('latency') else '≥'} "
        f"{_fmt(v['threshold'])} | {'PASS' if v['pass'] else 'FAIL'} |"
        for k, v in g.items()
    )
    th = r["thresholds"]
    stage = "\n".join(
        f"| {k} | {v['p50']:.0f} | {v['p95']:.0f} |" for k, v in r["stage_latency_ms"].items()
    )
    return f"""# Evaluation report — {r["date"][:10]}

Commit `{r["commit"]}` · model `{r["model"]}` · corpus {r["corpus"]["hadiths"]} hadiths,
{r["corpus"]["texts"]} texts, {r["corpus"]["chunks"]} indexed chunks.

Test set: {r["datasets"]["test"]} items. Dev set (calibration only): {r["datasets"]["dev"]}
items. Held-out hadiths (excluded from retrieval, used as not-in-corpus negatives):
{r["datasets"]["heldout_hadiths"]}.

Environment: {r["environment"]["cpus_visible"]} visible CPUs ({r["environment"]["cpu"]}),
model inference limited to {r["environment"]["torch_threads"]} threads to approximate the
2 vCPU latency gate; PostgreSQL ran on the same machine. Peak RSS of the evaluation
process: {r["peak_rss_mb"]} MB.

## Release gates (v0.1)

| gate | value | target | result |
|---|---|---|---|
{gate_rows}

## Test set — overall

{_table({"all": r["test"]["overall"]}, "set")}

## By match type

{_table(r["test"]["match_type"], "match_type")}

## By language

{_table(r["test"]["lang"], "lang")}

Metric definitions are in `src/hadith_check/evaluation/metrics.py`. Recall and MRR are
computed on positive items only; NOT_FOUND accuracy on negative items only; FOUND
precision over every FOUND segment.

## Decision thresholds (calibrated on dev)

| found_lexical | found_dense | found_margin | closest_dense | closest_lexical |
|---|---|---|---|---|
| {th["found_lexical"]} | {th["found_dense"]} | {th["found_margin"]} \
| {th["closest_dense"]} | {th["closest_lexical"]} |

Calibration target: FOUND precision ≥ {r["calibration"]["target_precision"]} on dev
(reached {r["calibration"]["dev_found_precision"]:.3f} with
{int(r["calibration"]["dev_found_correct"])} correct FOUND segments); CLOSEST cut-offs
keep {r["calibration"]["negative_keep"]:.0%} of dev negatives at NOT_FOUND.

## Latency by stage (ms, per segment)

| stage | p50 | p95 |
|---|---|---|
{stage}

## Method and limitations

- Synthetic queries are built from hadith-api texts only (HadeethEnc's terms forbid
  modifying its texts), with seeded noise: truncation, dropped and swapped words, letter
  confusions and removed diacritics. "reworded" here means surface noise, not a real
  paraphrase; real paraphrases need the hand-labelled set (planned).
- "translated" queries are published translations from the corpus, so their exact text
  is indexed; this measures matching of forwarded translations, not machine-translated
  or paraphrased ones.
- Gold labels are compared at cluster level (identical normalized matn). A near-variant
  of the gold hadith in another collection counts as wrong, which makes FOUND precision
  conservative.
- Negatives: hand-written everyday messages (not_hadith) and held-out hadiths with no
  near-duplicate in the corpus (not_in_corpus).
- Not yet covered: OCR inputs (M4), misattributed and variant forwards, real forwards.
"""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="hadith-check-eval")
    p.add_argument("command", choices=["generate", "eval"])
    p.add_argument("--threads", type=int, default=EVAL_THREADS)
    args = p.parse_args(argv)
    settings = get_settings()
    engine = create_engine(settings.sqlalchemy_url())
    if args.command == "generate":
        cmd_generate(engine)
    else:
        from hadith_check.embed.constants import MODEL_TAG

        cmd_eval(engine, MODEL_TAG, args.threads)
    return 0


if __name__ == "__main__":
    sys.exit(main())
