"""Pinned, local-only MiniLM sentence embeddings (separate from NLI verification)."""

import hashlib
import importlib
import json
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from deepinvestigator.torch_runtime import configure_cpu_torch

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
DEFAULT_SNAPSHOT = Path("data/processed/model-cache/all-minilm-l6-v2") / REVISION
DIMENSIONS = 384
MAX_TOKENS = 256
FINGERPRINTS = {
    "config.json": "953f9c0d463486b10a6871cc2fd59f223b2c70184f49815e7efbcab5d8908b41",
    "model.safetensors": "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db",
    "modules.json": "84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf",
    "sentence_bert_config.json": "fc1993fde0a95c24ec6c022539d41cf6e2f7c9721e5415d6fb6897472a9cd4b7",
    "1_Pooling/config.json": "4be450dde3b0273bb9787637cfbd28fe04a7ba6ab9d36ac48e92b11e350ffc23",
    "special_tokens_map.json": "303df45a03609e4ead04bc3dc1536d0ab19b5358db685b6f3da123d05ec200e3",
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    "tokenizer_config.json": "acb92769e8195aabd29b7b2137a9e6d6e25c476a4f15aa4355c233426c61576b",
    "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
}


class MiniLMEmbeddingError(RuntimeError):
    """The local model is absent, invalid, or failed inference."""


def verify_snapshot(snapshot: Path) -> None:
    """Reject partial or modified snapshots before any Transformers loading."""
    if snapshot.name != REVISION:
        raise MiniLMEmbeddingError("MiniLM snapshot must use the pinned revision")
    for relative, expected in FINGERPRINTS.items():
        path = snapshot / relative
        try:
            with path.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError as error:
            raise MiniLMEmbeddingError(f"Missing local MiniLM artifact: {relative}") from error
        if actual != expected:
            raise MiniLMEmbeddingError(f"MiniLM artifact fingerprint mismatch: {relative}")
    pooling = json.loads((snapshot / "1_Pooling/config.json").read_text(encoding="utf-8"))
    sentence_config = json.loads(
        (snapshot / "sentence_bert_config.json").read_text(encoding="utf-8")
    )
    if (
        pooling["word_embedding_dimension"] != DIMENSIONS
        or pooling["pooling_mode_mean_tokens"] is not True
        or sentence_config["max_seq_length"] != MAX_TOKENS
    ):
        raise MiniLMEmbeddingError("Unexpected MiniLM pooling or token limit")


@lru_cache(maxsize=1)
def _load(snapshot: Path) -> tuple[Any, Any, Any]:
    verify_snapshot(snapshot)
    try:
        torch = importlib.import_module("torch")
        transformers = importlib.import_module("transformers")
        if torch.backends.cuda.is_built() or torch.version.hip is not None:
            raise MiniLMEmbeddingError("A CPU-only Torch build is required")
        configure_cpu_torch(torch, threads=4)
        options = {"local_files_only": True, "trust_remote_code": False}
        tokenizer = transformers.AutoTokenizer.from_pretrained(snapshot, use_fast=True, **options)
        model = transformers.AutoModel.from_pretrained(
            snapshot, use_safetensors=True, dtype=torch.float32, **options
        )
        if (
            not tokenizer.is_fast
            or model.config.hidden_size != DIMENSIONS
            or model.config.architectures != ["BertModel"]
        ):
            raise MiniLMEmbeddingError("Unexpected MiniLM model architecture")
        model.to(device="cpu", dtype=torch.float32).eval()
        return tokenizer, model, torch
    except MiniLMEmbeddingError:
        raise
    except Exception as error:
        raise MiniLMEmbeddingError("Could not load pinned local MiniLM model") from error


class MiniLMEmbedder:
    dimensions = DIMENSIONS
    identity = f"{MODEL_ID}@{REVISION}:sha256:{FINGERPRINTS['model.safetensors']}"

    def __init__(self, snapshot: Path = DEFAULT_SNAPSHOT) -> None:
        self._snapshot = snapshot.resolve()
        self.truncated_inputs = 0
        self._tokenizer, self._model, self._torch = _load(self._snapshot)

    def embed_many(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            vectors: list[list[float]] = []
            for start in range(0, len(texts), 16):
                batch = list(texts[start : start + 16])
                original = self._tokenizer(batch, truncation=False, add_special_tokens=True)
                self.truncated_inputs += sum(
                    len(tokens) > MAX_TOKENS for tokens in original["input_ids"]
                )
                inputs = self._tokenizer(
                    batch,
                    padding=True,
                    truncation=True,
                    max_length=MAX_TOKENS,
                    return_tensors="pt",
                )
                with self._torch.inference_mode():
                    hidden = self._model(**inputs).last_hidden_state
                    mask = inputs["attention_mask"].unsqueeze(-1).expand(hidden.size()).float()
                    pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)
                    normalized = self._torch.nn.functional.normalize(pooled, p=2, dim=1)
                if tuple(normalized.shape) != (len(batch), DIMENSIONS):
                    raise ValueError("Unexpected MiniLM embedding dimensions")
                vectors.extend(normalized.tolist())
            return vectors
        except Exception as error:
            raise MiniLMEmbeddingError("MiniLM encoding failed") from error
