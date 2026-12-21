"""Hand-labelled real forwarded messages: read, validate, score, summarize.

Real messages stay on the labeller's machine (``eval/real/private/``, git-ignored).
Only aggregate numbers are written to ``eval/real/results/``: never a message, an
image, a hadith key or an item id. These results are reported separately from the
synthetic sets, because they measure something different (real wording, real noise).

Usage: ``make eval-real`` (needs the database and the index, like ``make eval``).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from hadith_check.evaluation.datasets import EvalItem, MatchType
from hadith_check.evaluation.metrics import ItemOutcome, SegmentOutcome, summarize, wilson_upper

__all__ = ["COLUMNS", "LabelError", "Scored", "read_labels", "render", "summary"]

ROOT = Path(__file__).resolve().parents[3]
REAL = ROOT / "eval" / "real"
COLUMNS = (
    "id",
    "collected_on",
    "channel",
    "lang",
    "match_type",
    "gold_hadith_ids",
    "input_text",
    "image_file",
    "notes",
)
LABELS = {
    MatchType.EXACT,
    MatchType.PARTIAL,
    MatchType.REWORDED,
    MatchType.MERGED,
    MatchType.VARIANT,
    MatchType.TRANSLATED,
    MatchType.MISATTRIBUTED,
    MatchType.NOT_IN_CORPUS,
    MatchType.NOT_HADITH,
}
LANGS = {"ar", "tr", "en"}


class LabelError(ValueError):
    pass


def read_labels(path: Path, images: Path | None = None) -> list[EvalItem]:
    """Read the labelling CSV (``eval/real/template.csv`` format). Rows whose id starts
    with ``example`` are the template's examples and are skipped."""
    images = images or path.parent / "images"
    items: list[EvalItem] = []
    errors: list[str] = []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise LabelError(f"{path.name}: missing columns {missing}")
        seen: set[str] = set()
        for n, row in enumerate(reader, start=2):
            rid = (row["id"] or "").strip()
            if not rid or rid.startswith("example"):
                continue
            where = f"{path.name} line {n} ({rid})"
            if rid in seen:
                errors.append(f"{where}: duplicate id")
            seen.add(rid)
            try:
                mt = MatchType((row["match_type"] or "").strip())
            except ValueError:
                errors.append(f"{where}: unknown match_type {row['match_type']!r}")
                continue
            if mt not in LABELS:
                errors.append(f"{where}: match_type {mt.value} is not used for real messages")
            lang = (row["lang"] or "").strip()
            if lang not in LANGS:
                errors.append(f"{where}: lang must be one of {sorted(LANGS)}")
            gold = [k.strip() for k in (row["gold_hadith_ids"] or "").split(";") if k.strip()]
            negative = mt in (MatchType.NOT_IN_CORPUS, MatchType.NOT_HADITH)
            if negative and gold:
                errors.append(f"{where}: {mt.value} must have no gold_hadith_ids")
            if not negative and not gold:
                errors.append(
                    f"{where}: {mt.value} needs gold_hadith_ids (e.g. hadith-api:bukhari:1)"
                )
            for k in gold:
                if not (k.startswith("hadith-api:") or k.startswith("hadeethenc:")):
                    errors.append(f"{where}: {k!r} is not a hadith key")
            text = (row["input_text"] or "").strip()
            image = (row["image_file"] or "").strip()
            if bool(text) == bool(image):
                errors.append(f"{where}: give exactly one of input_text and image_file")
            if image and not (images / image).is_file():
                errors.append(f"{where}: image {image} not found in {images}")
            items.append(
                EvalItem(
                    id=rid,
                    lang=lang,
                    match_type=mt,
                    gold_hadith_ids=gold,
                    input_text=text or None,
                    image_path=str(images / image) if image else None,
                    notes=(row["channel"] or "").strip(),
                )
            )
    if errors:
        raise LabelError("\n".join(errors))
    return items


@dataclass(slots=True)
class Scored:
    outcome: ItemOutcome
    image: bool
    ocr_low_confidence: bool = False


def summary(scored: list[Scored]) -> dict[str, object]:
    """Aggregate numbers only (no texts, keys or ids)."""
    outs = [s.outcome for s in scored]
    by_type: dict[str, dict[str, float | int | None]] = {}
    for mt in sorted({o.match_type for o in outs}):
        by_type[mt] = summarize([o for o in outs if o.match_type == mt])
    by_lang = {
        lang: summarize([o for o in outs if o.lang == lang])
        for lang in sorted({o.lang for o in outs})
    }
    nic = [o for o in outs if o.match_type == MatchType.NOT_IN_CORPUS.value]
    nic_found = sum(1 for o in nic if any(s.status == "FOUND" for s in o.segments))
    return {
        "items": len(outs),
        "text_items": sum(1 for s in scored if not s.image),
        "image_items": sum(1 for s in scored if s.image),
        "ocr_low_confidence": sum(1 for s in scored if s.ocr_low_confidence),
        "overall": summarize(outs) if outs else {},
        "match_type": by_type,
        "lang": by_lang,
        "not_in_corpus_found": {
            "items": len(nic),
            "found": nic_found,
            "rate": nic_found / len(nic) if nic else None,
            "upper95": wilson_upper(nic_found, len(nic)),
        },
    }


def _fmt(v: object) -> str:
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:.0f}" if v >= 10 else f"{v:.3f}"
    return str(v)


_COLS = (
    "items",
    "recall@1",
    "recall@5",
    "found_precision",
    "found_precision_strict",
    "coverage",
    "closest_rate",
    "not_found_accuracy",
    "false_found_on_negatives",
    "latency_p95_ms",
)


def _table(rows: dict[str, dict[str, object]], first: str) -> str:
    head = f"| {first} | " + " | ".join(_COLS) + " |"
    sep = "|---" * (len(_COLS) + 1) + "|"
    body = [f"| {k} | " + " | ".join(_fmt(r.get(c)) for c in _COLS) + " |" for k, r in rows.items()]
    return "\n".join([head, sep, *body])


def render(r: dict[str, object]) -> str:
    nic = cast(dict[str, object], r["not_in_corpus_found"])
    overall = cast(dict[str, object], r["overall"])
    by_type = cast(dict[str, dict[str, object]], r["match_type"])
    by_lang = cast(dict[str, dict[str, object]], r["lang"])
    return f"""# Real forwarded messages — {str(r["date"])[:10]}

Hand-labelled real messages (`eval/real/`), scored with the installed decision
(commit `{r["commit"]}`). **Reported separately from the synthetic sets**: these are real
wordings, misattributions and screenshots, labelled by people. The messages themselves
are never committed; this file holds aggregate numbers only.

Items: {r["items"]} ({r["text_items"]} text, {r["image_items"]} images; {r["ocr_low_confidence"]}
images were too hard to read and were answered with a request for the text).

## Not-in-corpus safety

{nic["found"]} of {nic["items"]} not-in-corpus messages got FOUND
(rate {_fmt(nic["rate"])}, 95% upper bound {_fmt(nic["upper95"])}; gate on the synthetic
set: at most 1%).

## Overall

{_table({"all": overall}, "set")}

## By match type

{_table(by_type, "match_type")}

## By language

{_table(by_lang, "lang")}

Metric definitions: `src/hadith_check/evaluation/metrics.py`.
"""


def _score(items: list[EvalItem], threads: int) -> list[Scored]:  # pragma: no cover
    import torch
    from sqlalchemy import create_engine

    from hadith_check.config import get_settings
    from hadith_check.core.decision import decide
    from hadith_check.embed.bge_m3 import BgeM3Encoder
    from hadith_check.embed.constants import MODEL_TAG
    from hadith_check.evaluation.run import _clusters_of
    from hadith_check.ocr.engine import TesseractEngine, is_low_confidence
    from hadith_check.ocr.image import decode_image
    from hadith_check.search.pipeline import default_thresholds, search_segments
    from hadith_check.search.retriever import HybridRetriever

    torch.set_num_threads(threads)
    engine = create_engine(get_settings().sqlalchemy_url())
    th = default_thresholds()
    retriever = HybridRetriever(engine, BgeM3Encoder(threads=threads), MODEL_TAG)
    ocr = TesseractEngine(timeout=30.0)
    gold_map = _clusters_of(engine, {k for it in items for k in it.gold_hadith_ids})
    retriever.search("warm up")
    out: list[Scored] = []
    for it in items:
        t0 = time.perf_counter()
        text, low = it.input_text or "", False
        if it.image_path:
            res = ocr.recognize(decode_image(Path(it.image_path).read_bytes()))
            text, low = res.text, is_low_confidence(res)
        segs: list[SegmentOutcome] = []
        if text.strip() and not low:
            for _, sr in search_segments(retriever, text):
                d = decide(sr.candidates, th)
                segs.append(
                    SegmentOutcome(
                        d.status.value,
                        [c.cluster_id for c in sr.candidates[:10]],
                        [c.cluster_id for c in d.candidates],
                        [c.cluster_id for c in d.similar],
                    )
                )
        o = ItemOutcome(
            item_id=it.id,
            match_type=it.match_type.value,
            lang=it.lang,
            negative=it.is_negative,
            gold_clusters={gold_map[k] for k in it.gold_hadith_ids if k in gold_map},
            segments=segs or [SegmentOutcome("NOT_FOUND", [], [])],
            latency_ms=(time.perf_counter() - t0) * 1000,
        )
        out.append(Scored(o, image=bool(it.image_path), ocr_low_confidence=low))
    return out


def main(
    argv: list[str] | None = None,
    scorer: Callable[[list[EvalItem], int], list[Scored]] | None = None,
) -> int:
    p = argparse.ArgumentParser(prog="hadith-check-eval-real")
    p.add_argument("--labels", type=Path, default=REAL / "private" / "messages.csv")
    p.add_argument("--images", type=Path, default=None)
    p.add_argument("--out", type=Path, default=REAL / "results")
    p.add_argument("--threads", type=int, default=2)
    p.add_argument("--check", action="store_true", help="only validate the labels")
    args = p.parse_args(argv)
    try:
        items = read_labels(args.labels, args.images)
    except (LabelError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"{len(items)} labelled messages", flush=True)
    if args.check or not items:
        return 0
    from hadith_check.evaluation.run import _git_commit

    scored = (scorer or _score)(items, args.threads)
    now = datetime.now(UTC)
    r: dict[str, object] = {
        "date": now.isoformat(timespec="seconds"),
        "commit": _git_commit(),
        **summary(scored),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    stem = now.strftime("%Y-%m-%d")
    (args.out / f"{stem}.json").write_text(json.dumps(r, indent=2, ensure_ascii=False) + "\n")
    (args.out / f"{stem}.md").write_text(render(r))
    print(f"wrote {args.out / stem}.md and .json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
