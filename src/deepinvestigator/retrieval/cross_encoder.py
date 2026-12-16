"""Pinned MS MARCO cross-encoder; local CPU inference only."""

import hashlib
import importlib
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from time import perf_counter
from typing import Any

from deepinvestigator.retrieval.reranking import RerankingError

MODEL_ID = "cross-encoder/ms-marco-MiniLM-L6-v2"
REVISION = "233902d25c440f23af6f7d6e94d2946bac0bee0a"
DEFAULT_SNAPSHOT = Path("data/processed/model-cache/ms-marco-minilm-l6-v2") / REVISION
MAX_TOKENS = 512
FINGERPRINTS: dict[str, str] = {
    "config.json": "380e02c93f431831be65d99a4e7e5f67c133985bf2e77d9d4eba46847190bacc",
    "model.safetensors": "821d1aa69520101d6e0737f78a042ae25b19e5cb9160701909d10434f4aeb0ae",
    "README.md": "7c0ec39941d0d1d766ccde671f592971d82fe45b7eea550a80d1ea864ebc3baa",
    "special_tokens_map.json": "3c3507f36dff57bce437223db3b3081d1e2b52ec3e56ee55438193ecb2c94dd6",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "tokenizer_config.json": "a5c2e5a7b1a29a0702cd28c08a399b5ecc110c263009d17f7e3b415f25905fd8",
    "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
}


def verify_snapshot(snapshot: Path) -> None:
    if snapshot.name != REVISION or not FINGERPRINTS:
        raise RerankingError("Expected pinned cross-encoder snapshot")
    for name, expected in FINGERPRINTS.items():
        try:
            with (snapshot / name).open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError as error:
            raise RerankingError(f"Missing reranker artifact: {name}") from error
        if actual != expected:
            raise RerankingError(f"Reranker fingerprint mismatch: {name}")


@lru_cache(maxsize=1)
def _load(snapshot: Path) -> tuple[Any, Any, Any]:
    verify_snapshot(snapshot)
    try:
        torch = importlib.import_module("torch")
        transformers = importlib.import_module("transformers")
        if torch.backends.cuda.is_built() or torch.version.hip is not None:
            raise ValueError("CPU-only Torch required")
        torch.set_num_threads(4)
        options = {"local_files_only": True, "trust_remote_code": False}
        tokenizer = transformers.AutoTokenizer.from_pretrained(snapshot, use_fast=True, **options)
        model = transformers.AutoModelForSequenceClassification.from_pretrained(
            snapshot, use_safetensors=True, dtype=torch.float32, **options
        )
        if model.config.num_labels != 1 or model.config.max_position_embeddings != MAX_TOKENS:
            raise ValueError("Unexpected cross-encoder configuration")
        model.to(device="cpu", dtype=torch.float32).eval()
        return tokenizer, model, torch
    except Exception as error:
        raise RerankingError("Could not load local cross-encoder") from error


class CrossEncoderReranker:
    identity = f"{MODEL_ID}@{REVISION}"

    def __init__(self, snapshot: Path = DEFAULT_SNAPSHOT) -> None:
        self._tokenizer, self._model, self._torch = _load(snapshot.resolve())
        self.truncated_inputs = 0
        self.inference_seconds = 0.0

    def score_many(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        started = perf_counter()
        try:
            scores: list[float] = []
            for start in range(0, len(passages), 16):
                batch = list(passages[start : start + 16])
                queries = [query] * len(batch)
                original = self._tokenizer(queries, batch, truncation=False)
                self.truncated_inputs += sum(len(ids) > MAX_TOKENS for ids in original["input_ids"])
                inputs = self._tokenizer(
                    queries,
                    batch,
                    padding=True,
                    truncation="longest_first",
                    max_length=MAX_TOKENS,
                    return_tensors="pt",
                )
                with self._torch.inference_mode():
                    logits = self._model(**inputs).logits
                if tuple(logits.shape) != (len(batch), 1) or not self._torch.isfinite(logits).all():
                    raise ValueError("Expected finite (batch, 1) logits")
                scores.extend(logits[:, 0].tolist())
            return scores
        except Exception as error:
            raise RerankingError("Cross-encoder inference failed") from error
        finally:
            self.inference_seconds += perf_counter() - started
