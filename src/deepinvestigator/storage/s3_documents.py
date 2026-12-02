"""Read-only S3 document storage constrained to one bucket and prefix."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol, cast

from deepinvestigator.storage.models import (
    DocumentConnectionError,
    DocumentNotFoundError,
    DocumentPermissionError,
    DocumentStorageError,
    StoredDocument,
    StoredDocumentContent,
)


class S3DocumentError(DocumentStorageError):
    """An S3 document source could not be safely listed or synchronized."""


class S3Paginator(Protocol):
    """Minimal paginator contract needed from an S3 client."""

    def paginate(self, **kwargs: object) -> Iterable[Mapping[str, object]]: ...


class S3Client(Protocol):
    """Minimal read-only S3 client contract used by this adapter."""

    def get_paginator(self, operation_name: str) -> S3Paginator: ...

    def head_object(self, *, Bucket: str, Key: str) -> Mapping[str, object]: ...

    def get_object(self, *, Bucket: str, Key: str) -> Mapping[str, object]: ...


@dataclass(frozen=True)
class S3PdfObject:
    """A validated PDF object discovered under the configured prefix."""

    key: str
    filename: str
    size_bytes: int


class S3DocumentStorage:
    """List, check, and read PDFs from one private S3 bucket prefix."""

    def __init__(
        self,
        *,
        bucket: str,
        prefix: str,
        region_name: str,
        client: S3Client | None = None,
        max_file_bytes: int = 10 * 1024 * 1024,
    ) -> None:
        if not bucket.strip():
            raise S3DocumentError("S3 bucket must not be empty")
        normalized_prefix = prefix.strip("/")
        if not normalized_prefix:
            raise S3DocumentError("S3 prefix must not be empty")
        if not region_name.strip():
            raise S3DocumentError("AWS region must not be empty")
        if max_file_bytes <= 0:
            raise S3DocumentError("maximum PDF size must be positive")
        self.bucket = bucket
        self.prefix = f"{normalized_prefix}/"
        self.region_name = region_name
        self._client = client or _create_s3_client(region_name)
        self._max_file_bytes = max_file_bytes

    def list_documents(self) -> list[StoredDocument]:
        """List only PDF objects below the configured S3 prefix."""
        try:
            pages = self._client.get_paginator("list_objects_v2").paginate(
                Bucket=self.bucket, Prefix=self.prefix
            )
            objects = [
                self._validate_object(item)
                for page in pages
                for item in _contents(page)
                if _is_pdf_key(item.get("Key"))
            ]
        except S3DocumentError:
            raise
        except Exception as error:
            raise S3DocumentError("unable to list PDF objects from S3") from error
        if not objects:
            raise S3DocumentError(f"no PDF objects found under s3://{self.bucket}/{self.prefix}")
        filenames = [item.filename for item in objects]
        if len(set(filenames)) != len(filenames):
            raise S3DocumentError("S3 PDF keys must have unique filenames")
        ordered = sorted(objects, key=lambda item: item.key)
        return [self._as_stored_document(item) for item in ordered]

    def list_pdfs(self) -> list[StoredDocument]:
        """Backward-compatible name for callers of the original benchmark adapter."""
        return self.list_documents()

    def exists(self, key: str) -> bool:
        object_key = self._object_key(key)
        try:
            self._client.head_object(Bucket=self.bucket, Key=object_key)
        except Exception as error:
            if _error_code(error) in {"404", "NoSuchKey", "NotFound"}:
                return False
            message = f"unable to check s3://{self.bucket}/{object_key}"
            raise _storage_error(error, message) from error
        return True

    def read_document(self, key: str) -> StoredDocumentContent:
        object_key = self._object_key(key)
        try:
            response = self._client.get_object(Bucket=self.bucket, Key=object_key)
            body = response.get("Body")
            if not hasattr(body, "read"):
                raise S3DocumentError("S3 get-object response has no readable Body")
            content = body.read()
        except S3DocumentError:
            raise
        except Exception as error:
            message = f"unable to read s3://{self.bucket}/{object_key}"
            raise _storage_error(error, message) from error
        if not isinstance(content, bytes) or not 0 < len(content) <= self._max_file_bytes:
            raise S3DocumentError(f"S3 object size is invalid for {object_key}")
        return StoredDocumentContent(
            document=StoredDocument(
                key=key,
                filename=PurePosixPath(key).name,
                source_reference=f"s3://{self.bucket}/{object_key}",
                size_bytes=len(content),
            ),
            content=content,
        )

    def sync_to_directory(self, directory: Path) -> list[Path]:
        """Download listed PDFs to an ignored local corpus directory.

        Existing files with the same names are atomically replaced. This method
        never deletes local files or writes to S3.
        """
        directory.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for document in self.list_documents():
            target = directory / document.filename
            temporary = directory / f".{document.filename}.download"
            try:
                temporary.write_bytes(self.read_document(document.key).content)
                temporary.replace(target)
            except Exception as error:
                if temporary.exists():
                    temporary.unlink()
                message = f"unable to download s3://{self.bucket}/{document.key}"
                raise S3DocumentError(message) from error
            paths.append(target)
        return paths

    def _object_key(self, key: str) -> str:
        candidate = PurePosixPath(key)
        if (
            not key
            or candidate.is_absolute()
            or ".." in candidate.parts
            or not key.lower().endswith(".pdf")
        ):
            raise S3DocumentError("document key must be a relative PDF path")
        return f"{self.prefix}{candidate.as_posix()}"

    def _as_stored_document(self, item: S3PdfObject) -> StoredDocument:
        return StoredDocument(
            key=item.key.removeprefix(self.prefix),
            filename=item.filename,
            source_reference=f"s3://{self.bucket}/{item.key}",
            size_bytes=item.size_bytes,
        )

    def _validate_object(self, item: Mapping[str, object]) -> S3PdfObject:
        key = item.get("Key")
        size = item.get("Size")
        if not isinstance(key, str) or not key.startswith(self.prefix):
            raise S3DocumentError("S3 returned an object outside the configured prefix")
        filename = PurePosixPath(key).name
        if not filename.lower().endswith(".pdf") or filename in {"", ".", ".."}:
            raise S3DocumentError("S3 object key is not a safe PDF filename")
        if not isinstance(size, int) or not 0 < size <= self._max_file_bytes:
            raise S3DocumentError(f"S3 object size is invalid for {key}")
        return S3PdfObject(key=key, filename=filename, size_bytes=size)


def _contents(page: Mapping[str, object]) -> Iterable[Mapping[str, object]]:
    contents = page.get("Contents", [])
    if not isinstance(contents, list):
        raise S3DocumentError("S3 list response has an invalid Contents value")
    for item in contents:
        if not isinstance(item, Mapping):
            raise S3DocumentError("S3 list response contains an invalid object")
        yield item


def _is_pdf_key(key: object) -> bool:
    return isinstance(key, str) and key.lower().endswith(".pdf")


def _error_code(error: Exception) -> str | None:
    response = getattr(error, "response", None)
    if isinstance(response, Mapping):
        details = response.get("Error")
        if isinstance(details, Mapping):
            code = details.get("Code")
            return str(code) if code is not None else None
    return None


def _storage_error(error: Exception, message: str) -> DocumentStorageError:
    code = _error_code(error)
    if code in {"404", "NoSuchKey", "NotFound"}:
        return DocumentNotFoundError(message)
    if code in {"AccessDenied", "403"}:
        return DocumentPermissionError(message)
    if error.__class__.__name__ in {"EndpointConnectionError", "ConnectTimeoutError"}:
        return DocumentConnectionError(message)
    return S3DocumentError(message)


def _create_s3_client(region_name: str) -> S3Client:
    try:
        import boto3  # type: ignore[import-untyped]
    except ImportError as error:
        raise S3DocumentError("boto3 must be installed to use the S3 document source") from error
    return cast(S3Client, boto3.client("s3", region_name=region_name))


S3PdfSource = S3DocumentStorage
