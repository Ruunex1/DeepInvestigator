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
    score: float = Field(ge=-1, le=1)
    source_reference: str | None = None
