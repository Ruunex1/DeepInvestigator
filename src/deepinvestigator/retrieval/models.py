"""Versioned document and retrieval contracts."""

from pydantic import BaseModel, Field


class DocumentChunk(BaseModel):
    id: str
    document_id: str
    content_hash: str
    chunking_version: str
    page_number: int = Field(ge=1)
    start_character: int = Field(ge=0)
    content: str = Field(min_length=1)


class IngestedDocument(BaseModel):
    id: str
    filename: str
    content_hash: str
    chunk_count: int = Field(ge=0)
    ingestion_status: str
    source_reference: str | None = None


class RetrievedPassage(BaseModel):
    evidence_id: str
    document_id: str
    filename: str
    page_number: int
    content: str
    # Dense cosine, BM25 and RRF have different, uncalibrated scales.
    score: float = Field(allow_inf_nan=False)
    # Raw relevance logit, not confidence; absent in historical payloads.
    reranker_score: float | None = Field(default=None, allow_inf_nan=False)
    source_reference: str | None = None
