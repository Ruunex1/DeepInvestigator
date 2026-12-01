"""Tests for idempotent ingestion, attribution, and citation behavior."""

import pytest
from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.retrieval.metrics import recall_at_k, reciprocal_rank
from deepinvestigator.retrieval.service import IngestionError, RetrievalService


def _pages(_: bytes) -> list[str]:
    return [
        "Hydraulic pressure must remain below 200 bar.",
        "Inspect conveyor belt alignment weekly.",
    ]


def test_ingestion_is_idempotent_and_search_returns_evidence() -> None:
    service = RetrievalService(extractor=_pages)

    first = service.ingest_pdf("manual.pdf", b"synthetic-pdf")
    second = service.ingest_pdf("manual.pdf", b"synthetic-pdf")
    results = service.search("What is the hydraulic pressure limit?", limit=1)

    assert first.id == second.id
    assert first.chunk_count == 2
    assert results[0].filename == "manual.pdf"
    assert results[0].page_number == 1
    assert results[0].evidence_id


def test_ingestion_rejects_wrong_file_type_and_missing_evidence() -> None:
    service = RetrievalService(extractor=_pages)

    with pytest.raises(IngestionError, match="Only PDF"):
        service.ingest_pdf("manual.txt", b"not a PDF")
    assert service.search("unrelated phrase", limit=1) == []


def test_gold_evidence_is_defined_before_a_retrieval_miss() -> None:
    service = RetrievalService(extractor=_pages)
    document = service.ingest_pdf("manual.pdf", b"synthetic-pdf")

    expected = service.evidence_id_for_page(document.id, page_number=1)
    retrieved_ids = [
        result.evidence_id for result in service.search("astronomy telescope", limit=2)
    ]

    assert retrieved_ids == []
    assert recall_at_k(expected, retrieved_ids, 2) == 0.0
    assert reciprocal_rank(expected, retrieved_ids) == 0.0


def test_document_api_returns_source_attributed_evidence() -> None:
    service = RetrievalService(extractor=_pages)
    client = TestClient(create_app(retrieval_service=service))

    ingested = client.post(
        "/v1/documents",
        files={"file": ("manual.pdf", b"pdf", "application/pdf")},
    )
    results = client.get("/v1/documents/search", params={"query": "pressure limit"})

    assert ingested.status_code == 200
    assert results.status_code == 200
    assert results.json()[0]["filename"] == "manual.pdf"
    assert results.json()[0]["page_number"] == 1
