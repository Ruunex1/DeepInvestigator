"""Read-only local document storage used by default in development and tests."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from deepinvestigator.storage.models import (
    DocumentNotFoundError,
    DocumentStorageError,
    StoredDocument,
    StoredDocumentContent,
)


class LocalDocumentStorage:
    """Read PDFs from one local directory without allowing path traversal."""

    def __init__(self, directory: Path, *, max_file_bytes: int = 10 * 1024 * 1024) -> None:
        if max_file_bytes <= 0:
            raise DocumentStorageError("maximum PDF size must be positive")
        self.directory = directory
        self._max_file_bytes = max_file_bytes

    def list_documents(self) -> list[StoredDocument]:
        if not self.directory.exists():
            return []
        return [self._describe(path) for path in sorted(self.directory.rglob("*.pdf"))]

    def exists(self, key: str) -> bool:
        try:
            return self._path_for_key(key).is_file()
        except DocumentStorageError:
            return False

    def read_document(self, key: str) -> StoredDocumentContent:
        path = self._path_for_key(key)
        if not path.is_file():
            raise DocumentNotFoundError(f"local document not found: {key}")
        document = self._describe(path)
        return StoredDocumentContent(document=document, content=path.read_bytes())

    def _describe(self, path: Path) -> StoredDocument:
        size = path.stat().st_size
        if not 0 < size <= self._max_file_bytes:
            raise DocumentStorageError(f"local PDF size is invalid for {path.name}")
        key = path.relative_to(self.directory).as_posix()
        return StoredDocument(
            key=key,
            filename=path.name,
            source_reference=f"local://{key}",
            size_bytes=size,
        )

    def _path_for_key(self, key: str) -> Path:
        candidate = PurePosixPath(key)
        if (
            not key
            or candidate.is_absolute()
            or ".." in candidate.parts
            or not key.lower().endswith(".pdf")
        ):
            raise DocumentStorageError("document key must be a relative PDF path")
        path = self.directory.joinpath(*candidate.parts)
        try:
            path.resolve().relative_to(self.directory.resolve())
        except ValueError as error:
            raise DocumentStorageError("document key escapes the local directory") from error
        return path
