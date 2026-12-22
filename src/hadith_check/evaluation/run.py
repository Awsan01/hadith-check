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
import re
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
from hadith_check.core.decision import (
    Candidate,
    Thresholds,
    best_wording,
    decide,
    grouped,
    margin,
)
from hadith_check.core.decision import features as decision_features
from hadith_check.evaluation.calibrate import (
    LabeledSegment,
    SegmentFeatures,
    calibrate,
    calibrate_model,
)
from hadith_check.evaluation.datasets import EvalItem, MatchType, read_jsonl, write_jsonl
from hadith_check.evaluation.generate import (
    GenConfig,
    dev_extra_negatives,
    generate,
    load_corpus,
)
from hadith_check.evaluation.isolation import Verdict, check_keys
from hadith_check.evaluation.metrics import (
    ItemOutcome,
    SegmentOutcome,
    summarize,
    summarize_groups,
)
from hadith_check.search.pipeline import search_segments
from hadith_check.search.retriever import HybridRetriever

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / "data" / "eval" / "cache"  # searched candidates, to re-run decisions offline
DATASETS = ROOT / "eval" / "datasets"
REPORTS = ROOT / "eval" / "reports"
THRESHOLDS = ROOT / "src" / "hadith_check" / "search" / "thresholds.json"
EVAL_THREADS = 2  # the latency gate is defined on 2 vCPU

# Release gates (v0.1): (threshold, direction). "found_precision" counts a FOUND answer
# as right when the source hadith is the best-matching wording shown or one of the
# near-identical wordings listed with it (policy Q9); the strict value is reported too.
GATES: dict[str, tuple[float, str]] = {
    "recall@5_ar_exact_partial": (0.90, ">="),
    "found_precision": (0.95, ">="),
    "latency_p95_text_ms": (3000.0, "<="),
    # FOUND share over all not-in-corpus test texts: held-out hadiths and leave-gold-out
    # queries whose source passes the two-way check (evaluation/isolation.py).
    "not_in_corpus_found_rate": (0.01, "<="),
}
CACHE_VERSION = "v2"  # bump when the cached search results change shape
ISOLATION_VERSION = "v3"  # two-way not-in-corpus check (v2: one-way)

# Calibration on dev (never on test):
TARGET_PRECISION = 0.97  # FOUND precision, above the 0.95 gate
NEG_FOUND_MAX = 0.005  # FOUND share of not-in-corpus dev texts, half the 0.01 gate
STRICT_PRECISION_MIN = 0.96  # the best-matching wording shown is itself the source
# Near-identical wording cut-offs tried (core.wording), strictest first. The strictest
# one whose correct FOUND count is within COVERAGE_SLACK (share of dev positive
# segments) of the best feasible one is installed.
SIMILAR_GRID = (0.98, 0.96, 0.94, 0.92, 0.90, 0.88, 0.86, 0.84, 0.82, 0.80)
COVERAGE_SLACK = 0.01
_HELDOUT_RE = re.compile(r"held-out hadith (\S+);")
_EXTRA_RE = re.compile(r"dev-split hadith (\S+) searched without it")
EXTRA_NEGATIVES = DATASETS / "dev_extra_negatives.jsonl"
# Fold splits whose results are averaged when choosing the near-identical cut-off.
TAU_SEEDS = (7, 11, 13, 17, 19)


def extra_source(item: EvalItem) -> str | None:
    """The dev-split hadith an extra dev negative was made from (in its notes)."""
    m = _EXTRA_RE.search(item.notes)
    return m.group(1) if m else None


def mark_explained(retriever: HybridRetriever, searched: list[Searched]) -> None:
    """Measure ``Candidate.explained`` for the top candidate of each segment (cached
    searches from before the feature existed do not have it)."""
    for s in searched:
        for seg, cands in s.segments:
            for c in cands:
                c.explained = 0.0
            if cands:
                retriever.explain(seg, cands[0])


def heldout_source(item: EvalItem) -> str | None:
    """The held-out hadith a not-in-corpus item was made from (recorded in its notes)."""
    m = _HELDOUT_RE.search(item.notes)
    return m.group(1) if m else None


@dataclass(slots=True)
class Searched:
    item: EvalItem
    segments: list[tuple[str, list[Candidate]]]
    latency_ms: float
    timings: list[dict[str, float]]


def _equivalents(engine: Engine, keys: set[str], min_sim: float = 0.9) -> dict[str, set[int]]:
    """Clusters whose Arabic matn contains the gold matn almost word for word."""
    sql = text(
        """
        SELECT DISTINCT h2.cluster_id
        FROM hadiths h JOIN hadith_texts g ON g.hadith_id = h.id AND g.role = 'original'
        JOIN hadith_texts t ON t.role = 'original' AND g.matn_search <% t.matn_search
        JOIN hadiths h2 ON h2.id = t.hadith_id
        WHERE h.key = :k AND length(g.matn_search) >= 20
        """
    )
    out: dict[str, set[int]] = {}
    with engine.connect() as conn:
        conn.execute(text(f"SET pg_trgm.word_similarity_threshold = {min_sim}"))
        for k in sorted(keys):
            out[k] = {int(c) for c in conn.execute(sql, {"k": k}).scalars()}
    return out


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
    retriever: HybridRetriever,
    items: list[EvalItem],
    exclude: set[int],
    label: str,
    split_merged: bool = False,
    extra_exclude: dict[str, int] | None = None,
) -> list[Searched]:
    """Search every item; ``extra_exclude`` removes one more cluster per item id (the
    source of a leave-gold-out negative)."""
    out: list[Searched] = []
    t_start = time.time()
    for i, it in enumerate(items, start=1):
        t0 = time.perf_counter()
        segs = []
        timings = []
        excl = (
            exclude | {extra_exclude[it.id]}
            if extra_exclude and it.id in extra_exclude
            else exclude
        )
        for seg, res in search_segments(retriever, it.input_text or "", excl, split_merged):
            segs.append((seg, res.candidates))
            timings.append(res.timings_ms)
        out.append(Searched(it, segs, (time.perf_counter() - t0) * 1000, timings))
        if i % 100 == 0 or i == len(items):
            rate = i / (time.time() - t_start)
            print(f"[{label}] {i}/{len(items)} ({rate:.1f}/s)", flush=True)
    return out


def _cached(path: Path) -> list[Searched] | None:
    """Searched candidates from an earlier run (same code, data and index), if any.
    Pickle files are produced locally by this module only."""
    import pickle

    if not path.exists():
        return None
    with path.open("rb") as fh:
        data: list[Searched] = pickle.load(fh)  # noqa: S301 (our own local cache)
    print(f"using cached searches from {path.name}", flush=True)
    return data


def _verdicts(engine: Engine, keys: set[str], heldout: set[int]) -> dict[str, Verdict]:
    """Two-way not-in-corpus check for source hadiths (cached; see evaluation/isolation.py).
    Held-out clusters are not searchable, so they never count as holding a text."""
    return check_keys(engine, keys, heldout, cache=CACHE / f"isolated-{ISOLATION_VERSION}.json")


def leave_out_items(
    items: list[EvalItem], isolated: set[str], gold_map: dict[str, int]
) -> tuple[list[EvalItem], dict[str, int]]:
    """Leave-gold-out negatives: single-hadith positive queries whose source has no
    near-duplicate in the corpus, searched again with that source removed. Returns the
    items and, per item id, the cluster to exclude."""
    out: list[EvalItem] = []
    extra: dict[str, int] = {}
    for it in items:
        if it.is_negative or len(it.gold_hadith_ids) != 1:
            continue
        key = it.gold_hadith_ids[0]
        if key not in isolated or key not in gold_map:
            continue
        lo = EvalItem(
            id=f"{it.id}-lo",
            lang=it.lang,
            match_type=MatchType.LEAVE_OUT,
            input_text=it.input_text,
            notes=f"{it.id} ({it.match_type.value}) searched without its source {key}",
        )
        out.append(lo)
        extra[lo.id] = gold_map[key]
    return out, extra


def _search_cached(
    retriever: HybridRetriever,
    name: str,
    items: list[EvalItem],
    exclude: set[int],
    split_merged: bool,
    extra_exclude: dict[str, int] | None = None,
) -> list[Searched]:
    """Searched items, reusing an earlier run's results per item id (same code, data and
    index); only items that were not searched before are searched now."""
    path = CACHE / f"{name}.pkl"
    done = {s.item.id: s for s in (_cached(path) or [])}
    todo = [it for it in items if it.id not in done]
    if todo:
        retriever.search("warm up")  # load caches before timing
        for s in search_items(retriever, todo, exclude, name, split_merged, extra_exclude):
            done[s.item.id] = s
        _store(path, list(done.values()))
    return [done[it.id] for it in items]


def _store(path: Path, data: list[Searched]) -> None:
    import pickle

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        pickle.dump(data, fh)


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
    searched: list[Searched],
    gold_map: dict[str, int],
    th: Thresholds,
    equivalents: dict[str, set[int]] | None = None,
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
            equivalent_clusters={
                c for k in s.item.gold_hadith_ids for c in (equivalents or {}).get(k, set())
            },
            gold_alternatives=[
                {gold_map[k]} | (equivalents or {}).get(k, set())
                for k in s.item.gold_hadith_ids
                if k in gold_map
            ],
        )
        for _, cands in s.segments:
            d = decide(cands, th)
            o.segments.append(
                SegmentOutcome(
                    status=d.status.value,
                    ranked_clusters=[c.cluster_id for c in cands[:10]],
                    decided_clusters=[c.cluster_id for c in d.candidates],
                    similar_clusters=[c.cluster_id for c in d.similar],
                )
            )
        outs.append(o)
    return outs


def _labeled(
    searched: list[Searched], gold_map: dict[str, int], similar_min: float | None
) -> list[LabeledSegment]:
    """Dev segments with the decision features and labels for one grouping cut-off."""
    out: list[LabeledSegment] = []
    for s in searched:
        gold = {gold_map[k] for k in s.item.gold_hadith_ids if k in gold_map}
        group = s.item.id.removesuffix("-lo")
        for _, cands in s.segments:
            right = strict = False
            if cands:
                best, similar = best_wording(cands, grouped(cands, similar_min))
                right = any(c.cluster_id in gold for c in (best, *similar))
                strict = best.cluster_id in gold
            out.append(
                LabeledSegment(
                    x=decision_features(cands, similar_min),
                    top_correct=right,
                    negative=s.item.is_negative,
                    group=group,
                    strict_correct=strict,
                    # The CLOSEST cut-off keeps its earlier definition (original negatives).
                    closest_negative=s.item.is_negative
                    and s.item.match_type is not MatchType.LEAVE_OUT,
                )
            )
    return out


def calibrate_q9(
    dev: list[Searched], gold_map: dict[str, int], neg_found_max: float = NEG_FOUND_MAX
) -> tuple[Thresholds, dict[str, float], list[dict[str, object]]]:
    """Fit the decision for each near-identical wording cut-off and install the strictest
    one that keeps (almost) all of the best feasible coverage. Dev only."""
    n_pos = sum(len(s.segments) for s in dev if not s.item.is_negative)
    rows: list[dict[str, object]] = []
    fits: dict[float | None, tuple[Thresholds, dict[str, float]]] = {}
    for tau in (None, *SIMILAR_GRID):
        labeled = _labeled(dev, gold_map, tau)
        runs = [
            calibrate_model(
                labeled,
                target=TARGET_PRECISION,
                neg_found_max=neg_found_max,
                similar_min=tau,
                seed=seed,
            )
            for seed in TAU_SEEDS
        ]
        th, cal = runs[0]  # the installed fit (seed 7, as before)
        # Out-of-fold results depend on the random folds: average them over several
        # fold splits so that the cut-off choice does not follow the noise of one split.
        mean = {
            k: float(np.mean([c[k] for _, c in runs]))
            for k in ("dev_found_correct", "dev_found_precision", "dev_found_precision_strict")
        }
        worst_neg = max(c["dev_negative_found_rate"] for _, c in runs)
        cal = {
            **cal,
            **{f"{k}_mean": v for k, v in mean.items()},
            "dev_negative_found_rate_max": worst_neg,
        }
        feasible = (
            mean["dev_found_correct"] > 0
            and mean["dev_found_precision_strict"] >= STRICT_PRECISION_MIN
            and worst_neg <= neg_found_max
        )
        fits[tau] = (th, cal)
        rows.append({"similar_min": tau, "feasible": feasible, **cal})
        print(
            f"[calibrate] similar_min={tau}: mean correct FOUND "
            f"{cal['dev_found_correct_mean']:.1f}, installed fit {cal['dev_found_correct']:.0f}, "
            f"precision {cal['dev_found_precision']:.3f} "
            f"(strict {cal['dev_found_precision_strict']:.3f}), "
            f"not-in-corpus FOUND {cal['dev_negative_found_rate']:.3f}, feasible={feasible}",
            flush=True,
        )
    ok = [r for r in rows if r["feasible"] and r["similar_min"] is not None]
    if not ok:
        th, cal = fits[None]
        return th, {**cal, "similar_adopted": 0.0}, rows
    best_n = max(float(r["dev_found_correct_mean"]) for r in ok)  # type: ignore[arg-type]
    chosen = next(
        r
        for r in ok  # strictest first
        if float(r["dev_found_correct_mean"]) >= best_n - COVERAGE_SLACK * n_pos  # type: ignore[arg-type]
    )
    th, cal = fits[chosen["similar_min"]]  # type: ignore[index]
    return th, {**cal, "similar_adopted": 1.0, "dev_positive_segments": float(n_pos)}, rows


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
    "recall@5_lenient",
    "recall@10",
    "mrr",
    "found_precision",
    "found_precision_strict",
    "found_precision_lenient",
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


def cmd_generate_dev_negatives(engine: Engine) -> None:
    """Write eval/datasets/dev_extra_negatives.jsonl (calibration negatives, dev only)."""
    heldout_keys = set(json.loads((DATASETS / "heldout_keys.json").read_text()))
    heldout = set(_clusters_of(engine, heldout_keys).values())
    items = _load_split("dev") + _load_split("test")
    used = set(_clusters_of(engine, {k for it in items for k in it.gold_hadith_ids}).values())
    extra = dev_extra_negatives(engine, load_corpus(engine), used, heldout)
    n = write_jsonl(EXTRA_NEGATIVES, extra)
    print(f"wrote {n} items to {EXTRA_NEGATIVES.name}")


def cmd_generate(engine: Engine) -> None:
    corpus = load_corpus(engine)
    sets, heldout = generate(engine, corpus, GenConfig())
    DATASETS.mkdir(parents=True, exist_ok=True)
    for split, items in sets.items():
        n = write_jsonl(DATASETS / f"synthetic_{split}.jsonl", items)
        print(f"wrote {n} items to synthetic_{split}.jsonl")
    (DATASETS / "heldout_keys.json").write_text(json.dumps(heldout, indent=0) + "\n")
    print(f"held out {len(heldout)} hadiths")


def cmd_eval(
    engine: Engine,
    model: str,
    threads: int,
    split_merged: bool = False,
    install: bool = True,
    rerank: bool = False,
    rule: str = "model",
    tag_suffix: str = "",
    neg_found_max: float = NEG_FOUND_MAX,
) -> None:
    import torch

    from hadith_check.embed.bge_m3 import BgeM3Encoder

    torch.set_num_threads(threads)
    reranker = None
    if rerank:
        from hadith_check.embed.reranker import BgeReranker

        reranker = BgeReranker()
    retriever = HybridRetriever(engine, BgeM3Encoder(threads=threads), model, reranker=reranker)
    heldout_keys = set(json.loads((DATASETS / "heldout_keys.json").read_text()))
    dev, test = _load_split("dev"), _load_split("test")
    all_gold = {k for it in dev + test for k in it.gold_hadith_ids}
    gold_map = _clusters_of(engine, all_gold)
    exclude = set(_clusters_of(engine, heldout_keys).values())
    single = {
        it.gold_hadith_ids[0]
        for it in dev + test
        if not it.is_negative and len(it.gold_hadith_ids) == 1
    }
    held = {k for it in dev + test if (k := heldout_source(it))}
    verdicts = _verdicts(engine, single | held, exclude)
    isolated = {k for k, v in verdicts.items() if v.isolated}
    dev_lo, dev_lo_x = leave_out_items(dev, isolated, gold_map)
    test_lo, test_lo_x = leave_out_items(test, isolated, gold_map)
    # Held-out items whose text is still in the searchable corpus are not fair negatives.
    dropped = {
        it.id: verdicts[k]
        for it in dev + test
        if (k := heldout_source(it)) is not None and not verdicts[k].isolated
    }

    tag = (
        ("split" if split_merged else "base") + ("-rerank" if rerank else "") + "-" + CACHE_VERSION
    )
    dev_s = [
        s
        for s in _search_cached(retriever, f"{tag}-dev", dev, exclude, split_merged)
        if s.item.id not in dropped
    ]
    dev_lo_s = _search_cached(
        retriever, f"{tag}-dev-leaveout", dev_lo, exclude, split_merged, dev_lo_x
    )
    # Extra dev negatives (calibration only), each searched without its own source.
    extra = read_jsonl(EXTRA_NEGATIVES) if EXTRA_NEGATIVES.exists() else []
    extra_src = _clusters_of(engine, {k for it in extra if (k := extra_source(it))})
    extra_x = {it.id: extra_src[k] for it in extra if (k := extra_source(it)) in extra_src}
    dev_x_s = _search_cached(retriever, f"{tag}-dev-extra", extra, exclude, split_merged, extra_x)
    for part in (dev_s, dev_lo_s, dev_x_s):
        mark_explained(retriever, part)
    grid: list[dict[str, object]] = []
    if rule == "model":
        th, cal, grid = calibrate_q9(dev_s + dev_lo_s + dev_x_s, gold_map, neg_found_max)
    else:
        feats = [
            f
            for s in dev_s
            for f in _features(s, {gold_map[k] for k in s.item.gold_hadith_ids if k in gold_map})
        ]
        th, cal = calibrate(feats)
    payload = {
        "decision_rule": rule,
        **th.to_dict(),
        "calibration": cal,
        "embedding_model": model,
        "calibrated_on": "dev",
        "split_merged": split_merged,
    }
    if install:
        THRESHOLDS.write_text(json.dumps(payload, indent=2) + "\n")

    test_s = [
        s
        for s in _search_cached(retriever, f"{tag}-test", test, exclude, split_merged)
        if s.item.id not in dropped
    ]
    test_lo_s = _search_cached(
        retriever, f"{tag}-test-leaveout", test_lo, exclude, split_merged, test_lo_x
    )
    for part in (test_s, test_lo_s):
        mark_explained(retriever, part)
    test_gold = {k for it in test for k in it.gold_hadith_ids}
    outs = _outcomes(test_s, gold_map, th, _equivalents(engine, test_gold))
    lo_outs = _outcomes(test_lo_s, gold_map, th)
    overall = summarize(outs)
    groups = summarize_groups(outs)
    ar_ep = [o for o in outs if o.lang == "ar" and o.match_type in ("exact", "partial")]
    nic = [o for o in outs if o.match_type == MatchType.NOT_IN_CORPUS.value]
    nic_sum = summarize(nic)
    lo_sum = summarize(lo_outs)
    both_sum = summarize(nic + lo_outs)
    gate_vals = {
        "recall@5_ar_exact_partial": summarize(ar_ep)["recall@5"],
        "found_precision": overall["found_precision"],
        "latency_p95_text_ms": overall["latency_p95_ms"],
        "not_in_corpus_found_rate": both_sum["false_found_on_negatives"],
    }
    gates = {
        k: {
            "value": v,
            "threshold": GATES[k][0],
            "direction": GATES[k][1],
            "pass": v is not None
            and (float(v) <= GATES[k][0] if GATES[k][1] == "<=" else float(v) >= GATES[k][0]),
        }
        for k, v in gate_vals.items()
    }
    safety: dict[str, object] = {
        name: {
            "items": int(sm["negatives"] or 0),
            "found": int(sm["negatives_found"] or 0),
            "closest_only": int(sm["negatives_closest"] or 0),
            "not_found": int(sm["negatives"] or 0)
            - int(sm["negatives_found"] or 0)
            - int(sm["negatives_closest"] or 0),
            "found_rate": sm["false_found_on_negatives"],
            "found_rate_upper95": sm["false_found_upper95"],
        }
        for name, sm in (
            ("not_in_corpus", nic_sum),
            ("leave_out", lo_sum),
            ("combined", both_sum),
        )
    }
    test_ids = {it.id for it in test}
    safety["dropped"] = {
        "dev": sum(1 for i in dropped if i not in test_ids),
        "test": [
            {
                "item": i,
                "source": heldout_source(next(it for it in test if it.id == i)),
                "reason": v.reason,
                "by": v.by,
            }
            for i, v in sorted(dropped.items())
            if i in test_ids
        ],
        "leave_out_sources_checked": len(single),
        "leave_out_sources_isolated": len(single & isolated),
    }
    stage_names = ("encode", "dense", "sparse", "lexical", "similar", "total")
    stage = {
        name: {
            "p50": float(np.percentile([t.get(name, 0.0) for s in test_s for t in s.timings], 50)),
            "p95": float(np.percentile([t.get(name, 0.0) for s in test_s for t in s.timings], 95)),
        }
        for name in stage_names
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
        "datasets": {
            "dev": len(dev),
            "test": len(test),
            "heldout_hadiths": len(heldout_keys),
            "dev_leave_out": len(dev_lo),
            "dev_extra_negatives": len(extra),
            "test_leave_out": len(test_lo),
            "dev_heldout_dropped": sum(1 for i in dropped if i not in {it.id for it in test}),
            "test_heldout_dropped": sum(1 for i in dropped if i in {it.id for it in test}),
        },
        "environment": {
            "cpu": platform.processor() or platform.machine(),
            "cpus_visible": os.cpu_count(),
            "torch_threads": threads,
            "python": platform.python_version(),
        },
        "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
        "thresholds": th.to_dict(),
        "calibration": cal,
        "split_merged": split_merged,
        "reranker": rerank,
        "decision_rule": rule,
        "similar_grid": grid,
        "gates": gates,
        "not_in_corpus_safety": safety,
        "test": {"overall": overall, **groups},
        "stage_latency_ms": stage,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    stem = (
        now.strftime("%Y-%m-%d")
        + ("-threshold-rule" if rule != "model" else "")
        + ("-split" if split_merged else "")
        + ("-rerank" if rerank else "")
        + tag_suffix
    )
    (REPORTS / f"{stem}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    (REPORTS / f"{stem}.md").write_text(render_markdown(report))
    print(json.dumps(gates, indent=2))


def render_markdown(r: dict) -> str:  # type: ignore[type-arg]
    g = r["gates"]

    def direction(k: str, v: dict) -> str:  # type: ignore[type-arg]
        d = v.get("direction") or ("<=" if k.startswith("latency") else ">=")
        return "≤" if d == "<=" else "≥"

    gate_rows = "\n".join(
        f"| {k} | {_fmt(v['value'])} | {direction(k, v)} "
        f"{_fmt(v['threshold'])} | {'PASS' if v['pass'] else 'FAIL'} |"
        for k, v in g.items()
    )
    th = r["thresholds"]
    stage = "\n".join(
        f"| {k} | {v['p50']:.0f} | {v['p95']:.0f} |" for k, v in r["stage_latency_ms"].items()
    )
    cal = r["calibration"]
    if th.get("model"):
        weights = "\n".join(f"| {k} | {v:+.3f} |" for k, v in th["model"].items())
        neg_rule = ""
        if "negative_found_max" in cal:
            neg_rule = (
                f" and at most {cal['negative_found_max']:.1%} of dev not-in-corpus texts"
                f" with a FOUND answer (reached {cal['dev_negative_found_rate']:.2%} of"
                f" {int(cal['dev_negative_items'])})"
            )
        strict_note = ""
        if "dev_found_precision_strict" in cal:
            strict_note = f"; strict {cal['dev_found_precision_strict']:.3f}"
        decision_md = f"""A logistic model estimates the probability that the top candidate is the
right hadith from retrieval features (`core/decision.py`); it is a linear formula, not a
language model. FOUND when p >= {th["found_prob"]}, CLOSEST when p >= {th["closest_prob"]}.
Cut-offs were chosen on {int(cal["folds"])}-fold out-of-fold probabilities on dev for
FOUND precision >= {cal["target_precision"]} (reached {cal["dev_found_precision"]:.3f}
with {int(cal["dev_found_correct"])} correct FOUND segments{strict_note}){neg_rule}; the
CLOSEST cut-off keeps {cal["negative_keep"]:.0%} of dev negatives at NOT_FOUND.

| feature | weight |
|---|---|
{weights}"""
    else:
        decision_md = f"""Threshold rule: FOUND when lexical >= {th["found_lexical"]}, or dense >=
{th["found_dense"]} with a dense margin >= {th["found_margin"]}; CLOSEST when dense >=
{th["closest_dense"]} or lexical >= {th["closest_lexical"]}. Calibrated on dev for FOUND
precision >= {cal["target_precision"]} (reached {cal["dev_found_precision"]:.3f} with
{int(cal["dev_found_correct"])} correct FOUND segments)."""
    q9_md = _render_q9(r)
    safety_md = _render_safety(r)
    seg_mode = "paragraphs, lists and quotes"
    if r.get("split_merged"):
        seg_mode += ", plus splitting of pasted hadiths (core/split.py)"
    if r.get("reranker"):
        seg_mode += "; candidates re-ordered by bge-reranker-v2-m3"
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

Segmentation: {seg_mode}.

## Release gates (v0.1)

| gate | value | target | result |
|---|---|---|---|
{gate_rows}

{safety_md}
## Test set — overall

{_table({"all": r["test"]["overall"]}, "set")}

## By match type

{_table(r["test"]["match_type"], "match_type")}

## By language

{_table(r["test"]["lang"], "lang")}

Metric definitions are in `src/hadith_check/evaluation/metrics.py`. Recall and MRR are
computed on positive items only; NOT_FOUND accuracy on negative items only; FOUND
precision over every FOUND segment.

## Decision (calibrated on dev)

{decision_md}

{q9_md}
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
- Gold labels are compared at cluster level (identical normalized matn). FOUND
  precision counts an answer as right when the gold is the best-matching wording shown
  or a near-identical wording listed with it (policy Q9); "strict" only when the
  best-matching wording itself is the gold. The "lenient" columns also accept clusters
  whose Arabic matn contains the gold matn almost word for word (trigram word
  similarity >= 0.9). The FOUND precision gate uses the Q9 value; strict is reported
  next to it and was held at >= 0.96 on dev during calibration.
- Negatives: hand-written everyday messages (not_hadith) and held-out hadiths with no
  near-duplicate in the corpus (not_in_corpus). Leave-gold-out negatives (positive
  queries searched without their source, for sources with no near-duplicate) are used
  in calibration (dev) and reported separately for test; they are not in the tables.
- Not yet covered: misattributed and variant forwards, real forwards (OCR has its own
  report).
- Every report, including those of earlier decision rules, is kept in `eval/reports/`;
  the history and the reasons for each change are in `eval/reports/README.md`.
"""


def _render_q9(r: dict) -> str:  # type: ignore[type-arg]
    grid = r.get("similar_grid") or []
    if not grid:
        return ""
    th = r["thresholds"]
    chosen = th.get("similar_min")

    def val(g: dict, k: str) -> float:  # type: ignore[type-arg]
        return float(g.get(f"{k}_mean", g[k]))

    rows = "\n".join(
        f"| {'none' if g['similar_min'] is None else g['similar_min']} | "
        f"{val(g, 'dev_found_correct'):.1f} | {val(g, 'dev_found_precision'):.3f} | "
        f"{val(g, 'dev_found_precision_strict'):.3f} | "
        f"{g.get('dev_negative_found_rate_max', g['dev_negative_found_rate']):.3f} | "
        f"{'yes' if g['feasible'] else 'no'} | "
        f"{'**installed**' if g['similar_min'] == chosen and chosen is not None else ''} |"
        for g in grid
    )
    o = r["test"]["overall"]
    return f"""## Near-identical wording (policy Q9)

Candidates whose Arabic matn is near-identical to the top match (`core/wording.py`:
shared words in the same order, 2·matched / (words in both), the lower of both
directions) are grouped with it: the reply shows the best-matching wording and lists
the others as "similar wording also in", never as "the same hadith". Different hadiths
are not grouped, so the decision stays CLOSEST when the top results differ.

The cut-off was chosen on dev only. For each value the decision model and its cut-offs
were refitted with 5 different random fold splits and the results averaged; a value is
feasible when the mean strict precision >= 0.96 and no split gives FOUND on more than
0.5% of dev not-in-corpus texts (precision >= 0.97 holds by construction). The installed
value is the strictest feasible one within 1% (of dev positive segments) of the most
correct FOUND answers.

| similar_min | correct FOUND (mean) | precision | strict | neg. FOUND (worst) | feasible | |
|---|---|---|---|---|---|---|
{rows}

Test: {o["found_with_similar"]} of {o["found_segments"]} FOUND answers list a similar
wording; FOUND precision {_fmt(o["found_precision"])} (strict
{_fmt(o["found_precision_strict"])}).
"""


def _render_safety(r: dict) -> str:  # type: ignore[type-arg]
    sf = r.get("not_in_corpus_safety")
    if not sf:
        return ""

    def line(name: str, label: str) -> str:
        x = sf.get(name)
        if not x or not x["items"]:
            return f"| {label} | 0 | – | – | – | – |"
        rate = _pct(x["found_rate"])
        upper = _pct(x["found_rate_upper95"])
        return (
            f"| {label} | {x['items']} | {x['not_found']} | {x['found']} ({rate}; "
            f"95% upper bound {upper}) | {x['closest_only']} | "
            f"{x['found']} FOUND / {x['closest_only']} CLOSEST |"
        )

    dropped = sf.get("dropped")
    dropped_md = ""
    if dropped is not None:
        rows = "\n".join(
            f"| {d['item']} | {d['source']} | {d['reason']} | {d['by']} |" for d in dropped["test"]
        )
        dropped_md = f"""
Negatives must not be in the searchable corpus under another number. A source text
counts as not in the corpus only if no searchable text contains it **and** none covers
at least half of it (`evaluation/isolation.py`, applied the same way to dev and test).
Leave-gold-out sources passing the check: {dropped["leave_out_sources_isolated"]} of
{dropped["leave_out_sources_checked"]}. Held-out items set aside: {dropped["dev"]} on dev,
{len(dropped["test"])} on test:

| test item | held-out source | reason | other hadith |
|---|---|---|---|
{rows}
"""
    return f"""## Not-in-corpus safety (gate: FOUND on at most 1%)

| set | texts | NOT_FOUND | FOUND | CLOSEST only | of those not NOT_FOUND |
|---|---|---|---|---|---|
{line("not_in_corpus", "held-out hadiths")}
{line("leave_out", "leave-gold-out queries")}
{line("combined", "**all not-in-corpus texts (gate)**")}

A FOUND answer here would name a hadith the text does not come from; CLOSEST shows
possible matches and asks the user to compare.
{dropped_md}
"""


def _pct(v: object) -> str:
    return "–" if v is None else f"{float(v):.1%}"  # type: ignore[arg-type]


def _ocr_set(split: str) -> tuple[str, str, str]:
    """(dataset file, item id prefix, image folder) of the OCR test or dev set."""
    if split == "dev":
        return "ocr_dev.jsonl", "ocrdev", "data/eval/ocr-dev"
    return "ocr_test.jsonl", "ocr", "data/eval/ocr"


def cmd_generate_ocr(split: str = "test") -> None:
    from hadith_check.evaluation.ocr_eval import build_ocr_items

    name, prefix, folder = _ocr_set(split)
    items = build_ocr_items(_load_split(split), prefix=prefix, folder=folder)
    n = write_jsonl(DATASETS / name, items)
    print(f"wrote {n} items to {name}")


def cmd_eval_ocr(
    engine: Engine, model: str, threads: int, split_merged: bool = False, split: str = "test"
) -> None:
    import torch

    from hadith_check.core.decision import decide
    from hadith_check.embed.bge_m3 import BgeM3Encoder
    from hadith_check.evaluation.ocr_eval import (
        BAD_CER,
        MAX_GOOD_FLAGGED,
        cer,
        choose_low_confidence,
        ensure_images,
    )
    from hadith_check.ocr.engine import LOW_CONFIDENCE, TesseractEngine
    from hadith_check.ocr.image import decode_image
    from hadith_check.search.pipeline import default_thresholds

    torch.set_num_threads(threads)
    th = default_thresholds()
    items = read_jsonl(DATASETS / _ocr_set(split)[0])
    made = ensure_images(items, ROOT)
    print(f"rendered {made} missing images")
    retriever = HybridRetriever(engine, BgeM3Encoder(threads=threads), model)
    ocr = TesseractEngine(timeout=30.0)
    heldout_keys = set(json.loads((DATASETS / "heldout_keys.json").read_text()))
    exclude = set(_clusters_of(engine, heldout_keys).values())
    gold_map = _clusters_of(engine, {k for it in items for k in it.gold_hadith_ids})
    retriever.search("warm up")

    outs: list[ItemOutcome] = []
    rows: list[dict[str, object]] = []
    for n, it in enumerate(items, start=1):
        data = (ROOT / (it.image_path or "")).read_bytes()
        t0 = time.perf_counter()
        res = ocr.recognize(decode_image(data))
        ocr_ms = (time.perf_counter() - t0) * 1000
        segs = []
        for _, sr in search_segments(retriever, res.text, exclude, split_merged):
            d = decide(sr.candidates, th)
            segs.append(
                SegmentOutcome(
                    status=d.status.value,
                    ranked_clusters=[c.cluster_id for c in sr.candidates[:10]],
                    decided_clusters=[c.cluster_id for c in d.candidates],
                    similar_clusters=[c.cluster_id for c in d.similar],
                )
            )
        total_ms = (time.perf_counter() - t0) * 1000
        outs.append(
            ItemOutcome(
                item_id=it.id,
                match_type=it.match_type.value,
                lang=it.lang,
                negative=it.is_negative,
                gold_clusters={gold_map[k] for k in it.gold_hadith_ids if k in gold_map},
                segments=segs or [SegmentOutcome("NOT_FOUND", [], [])],
                latency_ms=total_ms,
            )
        )
        spec = it.notes.split("; ", 1)[1]
        rows.append(
            {
                "id": it.id,
                "lang": it.lang,
                "cer": cer(it.input_text or "", res.text),
                "confidence": res.confidence,
                "ocr_ms": ocr_ms,
                "langs": res.langs,
                "font": spec.split(";")[0].split("=")[1],
                "dark": "dark=True" in spec,
                "rotated": "rotate=0.0" not in spec,
            }
        )
        if n % 20 == 0 or n == len(items):
            print(f"[ocr] {n}/{len(items)}", flush=True)

    def cer_stats(sel: list[dict[str, object]]) -> dict[str, float]:
        v = np.array([float(r["cer"]) for r in sel])  # type: ignore[arg-type]
        t = np.array([float(r["ocr_ms"]) for r in sel])  # type: ignore[arg-type]
        return {
            "n": float(len(v)),
            "cer_mean": float(v.mean()),
            "cer_median": float(np.median(v)),
            "ocr_ms_p50": float(np.percentile(t, 50)),
            "ocr_ms_p95": float(np.percentile(t, 95)),
        }

    cer_groups: dict[str, dict[str, float]] = {"all": cer_stats(rows)}
    for key in ("lang", "font", "dark", "rotated"):
        for val in sorted({str(r[key]) for r in rows}):
            cer_groups[f"{key}={val}"] = cer_stats([r for r in rows if str(r[key]) == val])

    overall = summarize(outs)
    groups = summarize_groups(outs)
    # Low-confidence policy: readings below the cut-off are shown back and not searched.
    by_langs: dict[str, list[tuple[float, float]]] = {}
    for r in rows:
        by_langs.setdefault(str(r["langs"]), []).append(
            (float(r["confidence"]), float(r["cer"]))  # type: ignore[arg-type]
        )
    chosen = {k: choose_low_confidence(v) for k, v in sorted(by_langs.items())}
    flagged = [
        0 <= float(r["confidence"]) < LOW_CONFIDENCE.get(str(r["langs"]), 0.0)  # type: ignore[arg-type]
        for r in rows
    ]
    good = [float(r["cer"]) <= BAD_CER for r in rows]  # type: ignore[arg-type]
    kept = [o for o, f in zip(outs, flagged, strict=True) if not f]
    policy = {
        "installed_cutoff": LOW_CONFIDENCE,
        "chosen_on_this_set": chosen,
        "bad_cer": BAD_CER,
        "max_good_flagged": MAX_GOOD_FLAGGED,
        "flagged": sum(flagged),
        "flagged_bad": sum(f and not g for f, g in zip(flagged, good, strict=True)),
        "flagged_good": sum(f and g for f, g in zip(flagged, good, strict=True)),
        "bad": sum(not g for g in good),
        "good": sum(good),
        "flagged_found_correct": sum(
            1
            for o, f in zip(outs, flagged, strict=True)
            if f
            and any(
                s.status == "FOUND" and s.decided_clusters[0] in o.gold_clusters for s in o.segments
            )
        ),
        "searched": summarize(kept) if kept else None,
    }
    gate = {
        "value": overall["latency_p95_ms"],
        "threshold": 8000.0,
        "pass": overall["latency_p95_ms"] is not None
        and float(overall["latency_p95_ms"]) <= 8000.0,
    }
    now = datetime.now(UTC)
    report = {
        "date": now.isoformat(timespec="seconds"),
        "commit": _git_commit(),
        "model": model,
        "ocr_engine": "tesseract " + str(_tesseract_version()),
        "items": len(items),
        "environment": {"cpus_visible": os.cpu_count(), "torch_threads": threads},
        "thresholds": th.to_dict(),
        "gate_latency_p95_image_ms": gate,
        "cer": cer_groups,
        "low_confidence_policy": policy,
        "split": split,
        "test": {"overall": overall, **groups},
        "per_item": rows,
    }
    stem = now.strftime("%Y-%m-%d") + ("-ocr" if split == "test" else "-ocr-dev")
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"{stem}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    (REPORTS / f"{stem}.md").write_text(render_ocr_markdown(report))
    print(json.dumps({"gate": gate, "cer": cer_groups["all"], "policy": chosen}, indent=2))


def _render_ocr_policy(r: dict) -> str:  # type: ignore[type-arg]
    p = r.get("low_confidence_policy")
    if not p:
        return ""
    installed = ", ".join(f"{k}: {v}" for k, v in p["installed_cutoff"].items())
    chosen_rows = "\n".join(
        f"| cut-off this set would give, {k} | {c['cutoff']} (rejects {c['bad_flagged']:.0%} "
        f"of bad, {c['good_flagged']:.0%} of good readings) |"
        for k, c in p["chosen_on_this_set"].items()
    )
    searched = p.get("searched")
    searched_md = (
        "\n\nImages that were searched (confidence at or above the cut-off):\n\n"
        + _table({"searched": searched}, "set")
        if searched
        else ""
    )
    use = (
        "This is the OCR dev set: the cut-off chosen here is the one installed."
        if r.get("split") == "dev"
        else "The installed cut-off was chosen on the OCR dev set; this set only reports it."
    )
    return f"""## Low-confidence readings

A reading whose mean word confidence is below the cut-off is shown back to the user, who
is asked to send the text instead; it is not searched. A bad reading has a character
error rate above {p["bad_cer"]}. Per OCR model set, the cut-off is the highest one that
rejects at most {p["max_good_flagged"]:.0%} of the good readings, and never above the most
confident bad reading. {use}

| | value |
|---|---|
| installed cut-offs (`ocr/engine.py`) | {installed} |
{chosen_rows}
| images rejected at the installed cut-off | {p["flagged"]} of {p["good"] + p["bad"]} |
| of which bad readings | {p["flagged_bad"]} of {p["bad"]} |
| of which good readings | {p["flagged_good"]} of {p["good"]} |
| rejected images that would have been a correct FOUND | {p["flagged_found_correct"]} |{searched_md}
"""


def _tesseract_version() -> str:
    import pytesseract

    return str(pytesseract.get_tesseract_version())


def render_ocr_markdown(r: dict) -> str:  # type: ignore[type-arg]
    g = r["gate_latency_p95_image_ms"]
    cer_rows = "\n".join(
        f"| {k} | {int(v['n'])} | {v['cer_mean']:.3f} | {v['cer_median']:.3f} | "
        f"{v['ocr_ms_p50']:.0f} | {v['ocr_ms_p95']:.0f} |"
        for k, v in r["cer"].items()
    )
    return f"""# OCR evaluation report — {r["date"][:10]}

Commit `{r["commit"]}` · {r["ocr_engine"]} · model `{r["model"]}` · {r["items"]} rendered
images. Thresholds: the text thresholds calibrated on the dev set (no separate tuning for
images). Model inference limited to {r["environment"]["torch_threads"]} threads;
Tesseract runs single-threaded.

## Release gate

| gate | value | target | result |
|---|---|---|---|
| latency p95, image (ms) | {_fmt(g["value"])} | ≤ 8000 | {"PASS" if g["pass"] else "FAIL"} |

## OCR quality (character error rate on normalized text)

| group | n | CER mean | CER median | OCR p50 ms | OCR p95 ms |
|---|---|---|---|---|---|
{cer_rows}

{_render_ocr_policy(r)}
## Retrieval and decision on OCR output

{_table({"all": r["test"]["overall"]}, "set")}

### By match type

{_table(r["test"]["match_type"], "match_type")}

### By language

{_table(r["test"]["lang"], "lang")}

## Method and limitations

- Images are rendered, not photographed: clean fonts with seeded noise, small rotations,
  dark mode and JPEG compression. Real screenshots (chat bubbles, emojis, mixed
  layouts, phone photos of paper) are harder; a hand-collected image set is planned.
- Ground-truth texts come from hadith-api (Unlicense) only; HadeethEnc texts are never
  altered into test inputs.
- Long texts are cut at {900} characters before rendering, like a single screenshot.
"""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="hadith-check-eval")
    p.add_argument(
        "command",
        choices=["generate", "eval", "generate-ocr", "eval-ocr", "generate-dev-negatives"],
    )
    p.add_argument("--threads", type=int, default=EVAL_THREADS)
    p.add_argument("--split", action="store_true", help="separate pasted hadiths (M7)")
    p.add_argument("--rerank", action="store_true", help="use the bge-reranker-v2-m3")
    p.add_argument("--rule", choices=["model", "threshold"], default="model")
    p.add_argument("--tag", default="", help="suffix for the report file name")
    p.add_argument("--no-install", action="store_true", help="do not write the package thresholds")
    p.add_argument(
        "--ocr-split", choices=["test", "dev"], default="test", help="OCR set for *-ocr commands"
    )
    p.add_argument(
        "--neg-found-max",
        type=float,
        default=NEG_FOUND_MAX,
        help="largest FOUND share allowed on dev not-in-corpus texts during calibration",
    )
    args = p.parse_args(argv)
    settings = get_settings()
    engine = create_engine(settings.sqlalchemy_url())
    from hadith_check.embed.constants import MODEL_TAG

    if args.command == "generate":
        cmd_generate(engine)
    elif args.command == "generate-dev-negatives":
        cmd_generate_dev_negatives(engine)
    elif args.command == "generate-ocr":
        cmd_generate_ocr(args.ocr_split)
    elif args.command == "eval-ocr":
        cmd_eval_ocr(engine, MODEL_TAG, args.threads, args.split, args.ocr_split)
    else:
        cmd_eval(
            engine,
            MODEL_TAG,
            args.threads,
            args.split,
            install=not args.no_install,
            rerank=args.rerank,
            rule=args.rule,
            tag_suffix=f"-{args.tag}" if args.tag else "",
            neg_found_max=args.neg_found_max,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
