"""Environment-selected document storage with local mode as the safe default."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from deepinvestigator.storage.local_documents import LocalDocumentStorage
from deepinvestigator.storage.models import DocumentStorage, DocumentStorageError
from deepinvestigator.storage.s3_documents import S3DocumentStorage


@dataclass(frozen=True)
class DocumentStorageSettings:
    """Non-secret settings used to choose a document source."""

    backend: str = "local"
    local_directory: Path = Path("data/corpus")
    s3_bucket: str | None = None
    s3_prefix: str = "documents/manuals/"
    aws_region: str = "eu-north-1"

    @classmethod
    def from_environment(cls) -> DocumentStorageSettings:
        return cls(
            backend=os.environ.get("DEEPINVESTIGATOR_DOCUMENT_STORAGE", "local").lower(),
            local_directory=Path(
                os.environ.get("DEEPINVESTIGATOR_LOCAL_DOCUMENT_DIRECTORY", "data/corpus")
            ),
            s3_bucket=os.environ.get("DEEPINVESTIGATOR_S3_BUCKET"),
            s3_prefix=os.environ.get("DEEPINVESTIGATOR_S3_PREFIX", "documents/manuals/"),
            aws_region=os.environ.get("DEEPINVESTIGATOR_AWS_REGION", "eu-north-1"),
        )


def create_document_storage(settings: DocumentStorageSettings | None = None) -> DocumentStorage:
    """Build the configured storage adapter without performing network I/O."""
    resolved = settings or DocumentStorageSettings.from_environment()
    if resolved.backend == "local":
        return LocalDocumentStorage(resolved.local_directory)
    if resolved.backend == "s3":
        if not resolved.s3_bucket:
            raise DocumentStorageError("DEEPINVESTIGATOR_S3_BUCKET is required for S3 storage")
        return S3DocumentStorage(
            bucket=resolved.s3_bucket,
            prefix=resolved.s3_prefix,
            region_name=resolved.aws_region,
        )
    raise DocumentStorageError("DEEPINVESTIGATOR_DOCUMENT_STORAGE must be 'local' or 's3'")
