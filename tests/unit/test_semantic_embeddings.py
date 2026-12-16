"""Offline encoder-contract and shared application integration tests."""

import math
from collections.abc import Sequence
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.retrieval.config import EmbeddingSettings, create_embedder
from deepinvestigator.retrieval.minilm import MiniLMEmbeddingError, verify_snapshot
from deepinvestigator.retrieval.service import EmbeddingError, RetrievalService
from deepinvestigator.tools.documents import SearchDocumentsTool


class FakeEncoder:
    identity = "minilm-test@revision-a"
    dimensions = 2

    def __init__(self) -> None:
        self.batches: list[list[str]] = []
        self.fail = False

    def embed_many(self, texts: Sequence[str]) -> list[list[float]]:
        self.batches.append(list(texts))
        if self.fail:
            raise RuntimeError("model failure")
        return [[1.0, 0.0] if "pressure" in text.lower() else [0.0, 1.0] for text in texts]


def test_backend_selection_keeps_hashing_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPINVESTIGATOR_EMBEDDING_BACKEND", raising=False)
    assert create_embedder().identity == "hashing-dense-v1"
    assert create_embedder().dimensions == 256
    with pytest.raises(ValueError, match="BACKEND"):
        create_embedder(EmbeddingSettings(backend="unknown"))


def test_batch_query_consistency_and_provenance() -> None:
    encoder = FakeEncoder()
    service = RetrievalService(
        extractor=lambda _: ["Pressure limit 200 bar. Conveyor alignment."],
        embedder=encoder,
        chunk_words=3,
    )
    document = service.ingest_pdf("manual.pdf", b"pdf", source_reference="local://manual.pdf")
    assert len(encoder.batches) == 1 and len(encoder.batches[0]) == 2
    result = service.search("pressure", limit=1)[0]
    assert encoder.batches[-1] == ["pressure"]
    assert result.document_id == document.id
    assert result.evidence_id == service.evidence_id_for_page(document.id, 1)
    assert result.source_reference == "local://manual.pdf"
    assert result.page_number == 1
    assert math.isclose(result.score, 1.0)
    tool = SearchDocumentsTool(service).execute({"query": "pressure", "top_k": 1})
    assert tool.output["passages"][0]["evidence_id"] == result.evidence_id


def test_invalid_vectors_fail_atomically_and_model_errors_propagate() -> None:
    encoder = FakeEncoder()
    service = RetrievalService(extractor=lambda _: ["pressure"], embedder=encoder)
    encoder.embed_many = lambda _: [[float("nan"), 0.0]]  # type: ignore[method-assign]
    with pytest.raises(EmbeddingError):
        service.ingest_pdf("bad.pdf", b"pdf")
    assert not service._vectors and not service._documents
    encoder.embed_many = lambda _: [[1.0]]  # type: ignore[method-assign]
    with pytest.raises(EmbeddingError):
        service.ingest_pdf("bad.pdf", b"pdf")
    encoder.embed_many = lambda _: [[2.0, 0.0]]  # type: ignore[method-assign]
    with pytest.raises(EmbeddingError):
        service.ingest_pdf("bad.pdf", b"pdf")


def test_incompatible_index_and_model_failure() -> None:
    encoder = FakeEncoder()
    service = RetrievalService(extractor=lambda _: ["pressure"], embedder=encoder)
    service.ingest_pdf("manual.pdf", b"pdf")
    encoder.identity = "minilm-test@revision-b"
    with pytest.raises(EmbeddingError, match="re-index"):
        service.search("pressure")
    encoder.identity = "minilm-test@revision-a"
    encoder.fail = True
    with pytest.raises(EmbeddingError):
        service.search("pressure")


def test_api_ingestion_and_search_use_injected_encoder() -> None:
    encoder = FakeEncoder()
    service = RetrievalService(extractor=lambda _: ["pressure limit"], embedder=encoder)
    client = TestClient(create_app(retrieval_service=service))
    document = client.post(
        "/v1/documents", files={"file": ("manual.pdf", b"pdf", "application/pdf")}
    )
    response = client.get("/v1/documents/search", params={"query": "pressure"})
    assert document.status_code == response.status_code == 200
    assert response.json()[0]["document_id"] == document.json()["id"]
    assert encoder.batches == [["pressure limit"], ["pressure"]]


def test_api_embedding_failure_is_explicit_and_sanitized() -> None:
    encoder = FakeEncoder()
    service = RetrievalService(extractor=lambda _: ["pressure limit"], embedder=encoder)
    client = TestClient(create_app(retrieval_service=service))
    encoder.fail = True
    response = client.post(
        "/v1/documents", files={"file": ("manual.pdf", b"pdf", "application/pdf")}
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "Embedding backend unavailable"
    encoder.fail = False
    service.ingest_pdf("manual.pdf", b"pdf")
    encoder.fail = True
    response = client.get("/v1/documents/search", params={"query": "pressure"})
    assert response.status_code == 503
    assert response.json()["detail"] == "Embedding backend unavailable"


def test_missing_snapshot_fails_without_download(tmp_path: Path) -> None:
    with pytest.raises(MiniLMEmbeddingError, match="pinned revision"):
        verify_snapshot(tmp_path)
