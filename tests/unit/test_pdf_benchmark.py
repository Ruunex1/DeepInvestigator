from __future__ import annotations

import json
from pathlib import Path

import pytest

from deepinvestigator.evaluation.pdf_benchmark import (
    PdfBenchmarkCase,
    PdfBenchmarkError,
    build_pdf_corpus_index,
    run_pdf_benchmark,
    validate_manifest,
)


def _extractor(_: bytes) -> list[str]:
    return ["Cable tension must stay within range.", "Release requires review."]


def _index(tmp_path: Path):
    (tmp_path / "manual_B_rev2.pdf").write_bytes(b"synthetic-pdf")
    return build_pdf_corpus_index(tmp_path, extractor=_extractor)


def test_pdf_index_builds_content_free_manifest_and_ephemeral_vectors(tmp_path: Path) -> None:
    index = _index(tmp_path)

    assert index.manifest.documents[0].filename == "manual_B_rev2.pdf"
    assert index.manifest.documents[0].page_count == 2
    assert index.manifest.documents[0].chunk_count == 2
    assert len(index.service._vectors) == 2


def test_pdf_benchmark_scores_gold_pages_and_safe_abstention(tmp_path: Path) -> None:
    index = _index(tmp_path)
    cases = [
        PdfBenchmarkCase(
            id="pdf_001",
            split="heldout",
            category="retrieval",
            query="cable tension range",
            expected_passages=[{"filename": "manual_B_rev2.pdf", "page_number": 1}],
            answerable=True,
        ),
        PdfBenchmarkCase(
            id="pdf_002",
            split="heldout",
            category="safe_abstention",
            query="unrelated astronomy telescope",
            answerable=False,
        ),
    ]

    report = run_pdf_benchmark(index, cases, top_k=2)

    assert report.metrics.expected_passages_retrieved == 1
    assert report.metrics.safe_abstention_successes == 1
    assert report.cases[0]["expected_passages"] == ["manual_B_rev2.pdf:p1"]


def test_manifest_validation_rejects_different_local_corpus(tmp_path: Path) -> None:
    index = _index(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    payload = index.manifest.model_dump(mode="json")
    payload["corpus_content_hash"] = "different"
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(PdfBenchmarkError, match="does not match"):
        validate_manifest(manifest_path, index.manifest)
