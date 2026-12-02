"""Bridge controlled document storage into the existing PDF ingestion service."""

from deepinvestigator.retrieval.models import IngestedDocument
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.storage.models import DocumentStorage


def ingest_stored_document(
    retrieval: RetrievalService, storage: DocumentStorage, key: str
) -> IngestedDocument:
    """Read one selected stored PDF and retain its source reference in the index."""
    stored = storage.read_document(key)
    return retrieval.ingest_pdf(
        stored.document.filename,
        stored.content,
        source_reference=stored.document.source_reference,
    )
