"""Provider-neutral contracts for read-only document storage."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class DocumentStorageError(ValueError):
    """A document storage operation could not be completed."""


class DocumentNotFoundError(DocumentStorageError):
    """The requested document does not exist in the configured storage."""


class DocumentPermissionError(DocumentStorageError):
    """The configured identity may not access the requested document."""


class DocumentConnectionError(DocumentStorageError):
    """The configured document storage provider could not be reached."""


@dataclass(frozen=True)
class StoredDocument:
    """Content-free metadata for a document available to the ingestion pipeline."""

    key: str
    filename: str
    source_reference: str
    size_bytes: int


@dataclass(frozen=True)
class StoredDocumentContent:
    """A storage document and its bytes, read only when explicitly requested."""

    document: StoredDocument
    content: bytes


class DocumentStorage(Protocol):
    """Small interface shared by local and S3 PDF sources."""

    def list_documents(self) -> list[StoredDocument]: ...

    def exists(self, key: str) -> bool: ...

    def read_document(self, key: str) -> StoredDocumentContent: ...
