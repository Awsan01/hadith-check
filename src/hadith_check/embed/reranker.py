"""BAAI/bge-reranker-v2-m3 (Apache-2.0) cross-encoder, pinned to an exact revision.

Optional (RERANKER_ENABLED, off by default): it re-scores the top fused candidates by
reading the query and each candidate's text together. It only orders texts that already
exist; it never generates any.
"""

from __future__ import annotations

from pathlib import Path

import torch
from huggingface_hub import snapshot_download
from transformers import AutoModelForSequenceClassification, AutoTokenizer

__all__ = ["RERANKER_ID", "RERANKER_REVISION", "BgeReranker"]

RERANKER_ID = "BAAI/bge-reranker-v2-m3"
RERANKER_REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
_FILES = [
    "config.json",
    "model.safetensors",
    "sentencepiece.bpe.model",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
]


def reranker_dir(cache_dir: Path | None = None) -> Path:
    return Path(
        snapshot_download(
            RERANKER_ID,
            revision=RERANKER_REVISION,
            allow_patterns=_FILES,
            cache_dir=str(cache_dir) if cache_dir else None,
        )
    )


class BgeReranker:
    def __init__(self, path: Path | None = None, max_length: int = 512) -> None:
        src = path or reranker_dir()
        self.tokenizer = AutoTokenizer.from_pretrained(str(src))
        self.model = AutoModelForSequenceClassification.from_pretrained(str(src)).eval()
        self.max_length = max_length

    @torch.inference_mode()
    def score(self, query: str, passages: list[str]) -> list[float]:
        """Relevance in 0..1 for each passage (sigmoid of the model's logit)."""
        if not passages:
            return []
        batch = self.tokenizer(
            [[query, p] for p in passages],
            padding=True,
            truncation=True,
            max_length=self.max_length,
            return_tensors="pt",
        )
        logits = self.model(**batch).logits.view(-1).float()
        scores: list[float] = torch.sigmoid(logits).tolist()
        return scores
