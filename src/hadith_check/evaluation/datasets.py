"""Evaluation dataset format (JSONL), shared by synthetic and hand-labelled sets.

Fields: ``id``, ``input_text`` or ``image_path``, ``lang``, ``gold_hadith_ids`` (hadith
keys such as ``hadith-api:bukhari:1``; empty for negatives), ``match_type``, ``notes``.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path

__all__ = ["NEGATIVE_TYPES", "EvalItem", "MatchType", "read_jsonl", "write_jsonl"]


class MatchType(StrEnum):
    EXACT = "exact"
    PARTIAL = "partial"
    REWORDED = "reworded"
    MERGED = "merged"
    VARIANT = "variant"
    TRANSLATED = "translated"
    OCR = "ocr"
    MISATTRIBUTED = "misattributed"
    NOT_HADITH = "not_hadith"
    NOT_IN_CORPUS = "not_in_corpus"
    # A positive query searched with its source hadith removed from the index (only for
    # sources with no near-duplicate elsewhere): a not-in-corpus text by construction.
    LEAVE_OUT = "leave_out"


NEGATIVE_TYPES = frozenset({MatchType.NOT_HADITH, MatchType.NOT_IN_CORPUS, MatchType.LEAVE_OUT})


@dataclass(slots=True)
class EvalItem:
    id: str
    lang: str
    match_type: MatchType
    gold_hadith_ids: list[str] = field(default_factory=list)
    input_text: str | None = None
    image_path: str | None = None
    notes: str = ""

    @property
    def is_negative(self) -> bool:
        return self.match_type in NEGATIVE_TYPES

    def to_json(self) -> str:
        d = asdict(self)
        d["match_type"] = self.match_type.value
        d = {k: v for k, v in d.items() if v is not None}
        return json.dumps(d, ensure_ascii=False)

    @classmethod
    def from_dict(cls, d: dict[str, object]) -> EvalItem:
        return cls(
            id=str(d["id"]),
            lang=str(d["lang"]),
            match_type=MatchType(str(d["match_type"])),
            gold_hadith_ids=[str(x) for x in _as_list(d.get("gold_hadith_ids"))],
            input_text=d.get("input_text"),  # type: ignore[arg-type]
            image_path=d.get("image_path"),  # type: ignore[arg-type]
            notes=str(d.get("notes", "")),
        )


def _as_list(v: object) -> list[object]:
    return list(v) if isinstance(v, list) else []


def write_jsonl(path: Path, items: Iterable[EvalItem]) -> int:
    n = 0
    with path.open("w", encoding="utf-8") as fh:
        for it in items:
            fh.write(it.to_json() + "\n")
            n += 1
    return n


def read_jsonl(path: Path) -> list[EvalItem]:
    with path.open(encoding="utf-8") as fh:
        return [EvalItem.from_dict(json.loads(line)) for line in fh if line.strip()]
