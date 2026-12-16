"""Environment-selected embedding backend; hashing remains the offline default."""

import os
from dataclasses import dataclass
from pathlib import Path

from deepinvestigator.retrieval.reranking import Reranker
from deepinvestigator.retrieval.service import (
    EmbeddingEncoder,
    HashingDenseEmbedder,
    RetrievalService,
)


@dataclass(frozen=True)
class EmbeddingSettings:
    backend: str = "hashing-dense-v1"
    snapshot: Path | None = None

    @classmethod
    def from_environment(cls) -> "EmbeddingSettings":
        value = os.getenv("DEEPINVESTIGATOR_EMBEDDING_SNAPSHOT")
        return cls(
            backend=os.getenv("DEEPINVESTIGATOR_EMBEDDING_BACKEND", "hashing-dense-v1").lower(),
            snapshot=Path(value) if value else None,
        )


def create_embedder(settings: EmbeddingSettings | None = None) -> EmbeddingEncoder:
    resolved = settings or EmbeddingSettings.from_environment()
    if resolved.backend == "hashing-dense-v1":
        return HashingDenseEmbedder()
    if resolved.backend == "minilm-l6-v2":
        from deepinvestigator.retrieval.minilm import DEFAULT_SNAPSHOT, MiniLMEmbedder

        return MiniLMEmbedder(resolved.snapshot or DEFAULT_SNAPSHOT)
    raise ValueError("DEEPINVESTIGATOR_EMBEDDING_BACKEND must be hashing-dense-v1 or minilm-l6-v2")


def create_retrieval_service() -> RetrievalService:
    """Select retrieval independently of the dense embedding backend."""
    mode = os.getenv("DEEPINVESTIGATOR_RETRIEVAL_MODE", "dense").lower()
    if mode not in {"dense", "sparse", "hybrid"}:
        raise ValueError("DEEPINVESTIGATOR_RETRIEVAL_MODE must be dense, sparse or hybrid")
    return RetrievalService(
        mode=mode,
        embedder=create_embedder() if mode != "sparse" else None,
        reranker=create_reranker(),
    )


def create_reranker() -> Reranker | None:
    """Disabled by default, with no neural imports or downloads."""
    backend = os.getenv("DEEPINVESTIGATOR_RERANKER", "none").lower()
    if backend == "none":
        return None
    if backend != "minilm-ms-marco":
        raise ValueError("DEEPINVESTIGATOR_RERANKER must be none or minilm-ms-marco")
    from deepinvestigator.retrieval.cross_encoder import DEFAULT_SNAPSHOT, CrossEncoderReranker

    snapshot = os.getenv("DEEPINVESTIGATOR_RERANKER_SNAPSHOT")
    return CrossEncoderReranker(Path(snapshot) if snapshot else DEFAULT_SNAPSHOT)
