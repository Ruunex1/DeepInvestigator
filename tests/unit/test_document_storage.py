"""Tests for local storage selection and provider-neutral ingestion."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.retrieval.ingestion import ingest_stored_document
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.storage.config import create_document_storage
from deepinvestigator.storage.local_documents import LocalDocumentStorage
from deepinvestigator.storage.models import StoredDocument, StoredDocumentContent


class InMemoryStorage:
    def __init__(self, content: bytes) -> None:
        self.document = StoredDocument(
            key="manual.pdf",
            filename="manual.pdf",
            source_reference="s3://example/documents/manual.pdf",
            size_bytes=len(content),
        )
        self.content = content

    def list_documents(self) -> list[StoredDocument]:
        return [self.document]

    def exists(self, key: str) -> bool:
        return key == self.document.key

    def read_document(self, key: str) -> StoredDocumentContent:
        assert key == self.document.key
        return StoredDocumentContent(document=self.document, content=self.content)


def _pages(_: bytes) -> list[str]:
    return ["Conveyor alignment requires weekly inspection."]


def test_local_storage_is_the_default(monkeypatch) -> None:
    monkeypatch.delenv("DEEPINVESTIGATOR_DOCUMENT_STORAGE", raising=False)

    storage = create_document_storage()

    assert isinstance(storage, LocalDocumentStorage)


def test_equal_local_and_stored_bytes_keep_document_and_evidence_identifiers(
    tmp_path: Path,
) -> None:
    content = b"same-pdf-bytes"
    (tmp_path / "manual.pdf").write_bytes(content)
    local = LocalDocumentStorage(tmp_path)
    local_service = RetrievalService(extractor=_pages)
    stored_service = RetrievalService(extractor=_pages)

    local_result = ingest_stored_document(local_service, local, "manual.pdf")
    stored_result = ingest_stored_document(stored_service, InMemoryStorage(content), "manual.pdf")

    assert local_result.id == stored_result.id
    assert local_result.content_hash == stored_result.content_hash
    local_evidence = local_service.evidence_id_for_page(local_result.id, 1)
    stored_evidence = stored_service.evidence_id_for_page(stored_result.id, 1)
    assert local_evidence == stored_evidence


def test_storage_api_lists_and_ingests_through_existing_pipeline() -> None:
    storage = InMemoryStorage(b"pdf")
    service = RetrievalService(extractor=_pages)
    client = TestClient(create_app(retrieval_service=service, document_storage=storage))

    listed = client.get("/v1/documents/storage")
    ingested = client.post("/v1/documents/storage/manual.pdf")
    results = client.get("/v1/documents/search", params={"query": "alignment inspection"})

    assert listed.status_code == 200
    assert listed.json()[0]["key"] == "manual.pdf"
    assert ingested.status_code == 200
    assert ingested.json()["source_reference"] == "s3://example/documents/manual.pdf"
    assert results.json()[0]["source_reference"] == "s3://example/documents/manual.pdf"
