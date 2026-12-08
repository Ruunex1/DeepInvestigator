"""Tests for the narrowly scoped, read-only S3 document storage."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import pytest

from deepinvestigator.storage.models import (
    DocumentConnectionError,
    DocumentNotFoundError,
    DocumentPermissionError,
)
from deepinvestigator.storage.s3_documents import S3DocumentStorage


class FakeS3Error(Exception):
    def __init__(self, code: str) -> None:
        self.response: Mapping[str, object] = {"Error": {"Code": code}}


class FakeBody:
    def __init__(self, content: bytes) -> None:
        self.content = content

    def read(self) -> bytes:
        return self.content


class FakePaginator:
    def __init__(self, pages: list[Mapping[str, object]]) -> None:
        self.pages = pages
        self.arguments: dict[str, object] | None = None

    def paginate(self, **kwargs: object) -> Iterable[Mapping[str, object]]:
        self.arguments = kwargs
        return self.pages


class FakeS3Client:
    def __init__(
        self, pages: list[Mapping[str, object]], content: bytes = b"synthetic-pdf"
    ) -> None:
        self.paginator = FakePaginator(pages)
        self.content = content
        self.head_error: Exception | None = None
        self.get_error: Exception | None = None

    def get_paginator(self, operation_name: str) -> FakePaginator:
        assert operation_name == "list_objects_v2"
        return self.paginator

    def head_object(self, **_: object) -> Mapping[str, object]:
        if self.head_error:
            raise self.head_error
        return {"ContentLength": len(self.content)}

    def get_object(self, **_: object) -> Mapping[str, object]:
        if self.get_error:
            raise self.get_error
        return {"Body": FakeBody(self.content)}


def _client() -> FakeS3Client:
    return FakeS3Client(
        [
            {"Contents": [{"Key": "documents/manuals/manual_A_rev2.pdf", "Size": 12}]},
            {"Contents": [{"Key": "documents/manuals/manual_B_rev2.pdf", "Size": 12}]},
        ]
    )


def _storage(client: FakeS3Client) -> S3DocumentStorage:
    return S3DocumentStorage(
        bucket="fictional-test-manuals-bucket",
        prefix="documents/manuals/",
        region_name="eu-north-1",
        client=client,
    )


def test_lists_pdfs_across_pages_with_relative_keys() -> None:
    client = _client()

    documents = _storage(client).list_documents()

    assert [document.key for document in documents] == ["manual_A_rev2.pdf", "manual_B_rev2.pdf"]
    assert client.paginator.arguments == {
        "Bucket": "fictional-test-manuals-bucket",
        "Prefix": "documents/manuals/",
    }


def test_reads_and_checks_a_document_without_mutating_s3() -> None:
    storage = _storage(_client())

    assert storage.exists("manual_A_rev2.pdf") is True
    document = storage.read_document("manual_A_rev2.pdf")

    assert document.content == b"synthetic-pdf"
    assert document.document.source_reference == (
        "s3://fictional-test-manuals-bucket/documents/manuals/manual_A_rev2.pdf"
    )


def test_maps_missing_permission_and_connection_failures() -> None:
    missing = _client()
    missing.get_error = FakeS3Error("NoSuchKey")
    with pytest.raises(DocumentNotFoundError):
        _storage(missing).read_document("manual_A_rev2.pdf")

    denied = _client()
    denied.head_error = FakeS3Error("AccessDenied")
    with pytest.raises(DocumentPermissionError):
        _storage(denied).exists("manual_A_rev2.pdf")

    unavailable = _client()
    unavailable.get_error = type("EndpointConnectionError", (Exception,), {})()
    with pytest.raises(DocumentConnectionError):
        _storage(unavailable).read_document("manual_A_rev2.pdf")


def test_missing_object_returns_false_from_exists() -> None:
    client = _client()
    client.head_error = FakeS3Error("404")

    assert _storage(client).exists("manual_A_rev2.pdf") is False
