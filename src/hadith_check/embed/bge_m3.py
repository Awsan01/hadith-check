"""BAAI/bge-m3 encoder (MIT license): dense vectors and sparse lexical weights.

Dense: the first (CLS) hidden state, unit-length normalized, 1024 dimensions.
Sparse: ReLU(sparse_linear(hidden state)) per token; special tokens dropped; the max
weight is kept per vocabulary id. This mirrors the reference implementation in
FlagEmbedding without pulling in its dependencies.

The model is pinned to an exact Hugging Face revision so that index and query vectors
always come from the same weights.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from huggingface_hub import snapshot_download
from transformers import AutoModel, AutoTokenizer

from hadith_check.embed.constants import DIM, MODEL_ID, MODEL_REVISION, VOCAB_SIZE

__all__ = ["DIM", "MODEL_ID", "MODEL_REVISION", "VOCAB_SIZE", "BgeM3Encoder", "Encoded"]

_FILES = [
    "config.json",
    "pytorch_model.bin",
    "sparse_linear.pt",
    "sentencepiece.bpe.model",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
]


@dataclass(frozen=True, slots=True)
class Encoded:
    dense: np.ndarray  # (n, DIM) float32, L2-normalized
    sparse: list[dict[int, float]]  # per text: vocabulary id -> weight


def model_dir(cache_dir: Path | None = None) -> Path:
    """Download (once) and return the pinned model snapshot directory."""
    path = snapshot_download(
        MODEL_ID,
        revision=MODEL_REVISION,
        allow_patterns=_FILES,
        cache_dir=str(cache_dir) if cache_dir else None,
    )
    return Path(path)


class BgeM3Encoder:
    def __init__(
        self,
        path: Path | None = None,
        *,
        max_length: int = 512,
        threads: int | None = None,
        device: str = "cpu",
        bf16: bool = False,
    ) -> None:
        if threads:
            torch.set_num_threads(threads)
        src = path or model_dir()
        self.max_length = max_length
        self.device = torch.device(device)
        # bfloat16 autocast: ~3x faster bulk encoding on x86 CPUs with AVX-512/AMX and on
        # GPUs; vectors match float32 to cosine >= 0.9999 (measured). Queries use float32.
        self.bf16 = bf16
        self.tokenizer = AutoTokenizer.from_pretrained(str(src))
        self.model = AutoModel.from_pretrained(str(src)).eval().to(self.device)
        self.sparse_linear = torch.nn.Linear(DIM, 1)
        state = torch.load(src / "sparse_linear.pt", map_location="cpu", weights_only=True)
        self.sparse_linear.load_state_dict(state)
        self.sparse_linear.eval().to(self.device)
        self._special = {
            i
            for i in (
                self.tokenizer.cls_token_id,
                self.tokenizer.eos_token_id,
                self.tokenizer.pad_token_id,
                self.tokenizer.unk_token_id,
            )
            if i is not None
        }

    @torch.inference_mode()
    def encode(self, texts: list[str], batch_size: int = 16) -> Encoded:
        # Sort by length so that each batch pads as little as possible.
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        out_dense = np.zeros((len(texts), DIM), dtype=np.float32)
        out_sparse: list[dict[int, float]] = [{} for _ in texts]
        for start in range(0, len(order), batch_size):
            idx = order[start : start + batch_size]
            batch = self.tokenizer(
                [texts[i] for i in idx],
                padding=True,
                truncation=True,
                max_length=self.max_length,
                return_tensors="pt",
            )
            batch = batch.to(self.device)
            with torch.autocast(self.device.type, dtype=torch.bfloat16, enabled=self.bf16):
                hidden = self.model(**batch).last_hidden_state
                weights = torch.relu(self.sparse_linear(hidden)).squeeze(-1)
            hidden = hidden.float()
            dense = torch.nn.functional.normalize(hidden[:, 0], dim=-1).cpu()
            weights = weights.float().cpu()
            ids = batch["input_ids"].cpu()
            for row, i in enumerate(idx):
                out_dense[i] = dense[row].numpy()
                sw: dict[int, float] = {}
                for tok, w in zip(ids[row].tolist(), weights[row].tolist(), strict=True):
                    if tok in self._special or w <= 0:
                        continue
                    if w > sw.get(tok, 0.0):
                        sw[tok] = w
                out_sparse[i] = sw
        return Encoded(dense=out_dense, sparse=out_sparse)


def default_threads() -> int:
    return max(1, (os.cpu_count() or 1))
