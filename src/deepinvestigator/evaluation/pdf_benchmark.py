"""Separate PDF-backed retrieval benchmark; it does not alter the M5 synthetic suite."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from pydantic import BaseModel, Field
from pypdf import PdfReader

from deepinvestigator.retrieval.models import RetrievedPassage
from deepinvestigator.retrieval.service import (
    CHUNKING_VERSION,
    EMBEDDING_MODEL_VERSION,
    EmbeddingEncoder,
    RetrievalService,
)

PDF_BENCHMARK_VERSION = "pdf-manuals-v1"


class PdfCorpusDocument(BaseModel):
    """Stable, content-free provenance for one local PDF."""

    filename: str
    document_id: str
    content_hash: str
    page_count: int = Field(ge=1)
    chunk_count: int = Field(ge=1)


class PdfCorpusManifest(BaseModel):
    """The validated corpus configuration used by a PDF-backed run."""

    version: str = PDF_BENCHMARK_VERSION
    corpus_content_hash: str
    documents: list[PdfCorpusDocument]
    embedding_model: str = EMBEDDING_MODEL_VERSION
    embedding_dimensions: int = 256
    chunking_version: str = CHUNKING_VERSION
    chunk_words: int = 80


class ExpectedPassage(BaseModel):
    """Gold evidence defined independently of retrieval ranking."""

    filename: str
    page_number: int = Field(ge=1)


class PdfBenchmarkCase(BaseModel):
    """A public PDF retrieval case without an answer text."""

    id: str = Field(pattern=r"^pdf_[0-9]{3}$")
    split: str = Field(pattern=r"^(development|heldout)$")
    category: str
    query: str = Field(min_length=1)
    expected_passages: list[ExpectedPassage] = Field(default_factory=list)
    answerable: bool


class PdfBenchmarkMetrics(BaseModel):
    """Transparent retrieval and abstention denominators."""

    split: str
    cases_evaluated: int
    expected_passages: int
    expected_passages_retrieved: int
    evidence_recall_at_k: float | None
    cases_with_complete_evidence: int
    complete_evidence_rate: float
    safe_abstention_cases: int
    safe_abstention_successes: int
    safe_abstention_rate: float | None


class PdfBenchmarkReport(BaseModel):
    """Machine-readable, content-free results for a local PDF corpus."""

    benchmark_version: str = PDF_BENCHMARK_VERSION
    corpus: PdfCorpusManifest
    top_k: int
    metrics: PdfBenchmarkMetrics
    cases: list[dict[str, object]]
    limitations: list[str]


class PdfBenchmarkError(ValueError):
    """Raised for an invalid or unavailable local PDF benchmark corpus."""


@dataclass
class PdfCorpusIndex:
    """Ephemeral index plus its manifest; no cache or vectors are persisted."""

    service: RetrievalService
    manifest: PdfCorpusManifest


def build_pdf_corpus_index(
    directory: Path,
    *,
    extractor: Callable[[bytes], list[str]] | None = None,
    embedder: EmbeddingEncoder | None = None,
    mode: str = "dense",
) -> PdfCorpusIndex:
    """Read every PDF in a directory into a fresh in-memory retrieval index."""
    paths = sorted(directory.glob("*.pdf"))
    if not paths:
        raise PdfBenchmarkError(f"no PDFs found in {directory}")
    service = RetrievalService(extractor=extractor, embedder=embedder, mode=mode)
    documents: list[PdfCorpusDocument] = []
    aggregate = hashlib.sha256()
    for path in paths:
        content = path.read_bytes()
        document = service.ingest_pdf(path.name, content)
        if document.chunk_count == 0:
            raise PdfBenchmarkError(f"no text chunks extracted from {path.name}")
        page_count = len(extractor(content)) if extractor is not None else _page_count(content)
        documents.append(
            PdfCorpusDocument(
                filename=document.filename,
                document_id=document.id,
                content_hash=document.content_hash,
                page_count=page_count,
                chunk_count=document.chunk_count,
            )
        )
        aggregate.update(f"{document.filename}:{document.content_hash}\n".encode())
    return PdfCorpusIndex(
        service=service,
        manifest=PdfCorpusManifest(
            corpus_content_hash=aggregate.hexdigest(),
            documents=documents,
            embedding_model=service.embedding_identity,
            embedding_dimensions=service.embedding_dimensions,
        ),
    )


def load_pdf_cases(path: Path) -> list[PdfBenchmarkCase]:
    """Load a public JSONL PDF benchmark with stable IDs and split coverage."""
    cases = [
        PdfBenchmarkCase.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len({case.id for case in cases}) != len(cases):
        raise PdfBenchmarkError("PDF benchmark case IDs must be unique")
    if {case.split for case in cases} != {"development", "heldout"}:
        raise PdfBenchmarkError("PDF benchmark needs development and heldout cases")
    return cases


def run_pdf_benchmark(
    index: PdfCorpusIndex,
    cases: list[PdfBenchmarkCase],
    *,
    split: str = "heldout",
    top_k: int = 5,
) -> PdfBenchmarkReport:
    """Measure ranked gold-evidence coverage and safe abstention for local PDFs."""
    selected = [case for case in cases if case.split == split]
    if not selected or not 1 <= top_k <= 20:
        raise PdfBenchmarkError("split must have cases and top_k must be between 1 and 20")
    known_pages = {
        (document.filename, page)
        for document in index.manifest.documents
        for page in range(1, document.page_count + 1)
    }
    expected_total = retrieved_total = complete_cases = abstention_cases = abstention_successes = 0
    case_results: list[dict[str, object]] = []
    for case in selected:
        expected = {(item.filename, item.page_number) for item in case.expected_passages}
        if not expected <= known_pages:
            raise PdfBenchmarkError(f"case {case.id} references a page absent from the corpus")
        results = index.service.search(case.query, limit=top_k)
        returned = {(result.filename, result.page_number) for result in results}
        expected_total += len(expected)
        retrieved_total += len(expected & returned)
        complete_cases += int(bool(expected) and expected <= returned)
        if not case.answerable:
            abstention_cases += 1
            abstention_successes += int(not results)
        case_results.append(_case_result(case, results, expected))
    metrics = PdfBenchmarkMetrics(
        split=split,
        cases_evaluated=len(selected),
        expected_passages=expected_total,
        expected_passages_retrieved=retrieved_total,
        evidence_recall_at_k=(retrieved_total / expected_total) if expected_total else None,
        cases_with_complete_evidence=complete_cases,
        complete_evidence_rate=complete_cases / len(selected),
        safe_abstention_cases=abstention_cases,
        safe_abstention_successes=abstention_successes,
        safe_abstention_rate=(abstention_successes / abstention_cases)
        if abstention_cases
        else None,
    )
    return PdfBenchmarkReport(
        corpus=index.manifest,
        top_k=top_k,
        metrics=metrics,
        cases=case_results,
        limitations=[
            "This benchmark measures retrieval evidence coverage, not answer quality or diagnosis.",
            (
                "The index is rebuilt in memory for each run; no cache or persistent "
                "vector store is used."
            ),
            "Similarity is not calibrated confidence; abstention requires a separate policy.",
        ],
    )


def write_pdf_report(path: Path, report: PdfBenchmarkReport) -> None:
    """Write a diffable report without source PDF content."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")


def write_manifest(path: Path, manifest: PdfCorpusManifest) -> None:
    """Write a content-free manifest after a manually reviewed corpus update."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")


def validate_manifest(expected_path: Path, actual: PdfCorpusManifest) -> None:
    """Fail closed when local PDFs differ from the reviewed corpus manifest."""
    expected = PdfCorpusManifest.model_validate_json(expected_path.read_text(encoding="utf-8"))
    if expected != actual:
        raise PdfBenchmarkError("local PDF corpus does not match the reviewed manifest")


def _case_result(
    case: PdfBenchmarkCase,
    results: list[RetrievedPassage],
    expected: set[tuple[str, int]],
) -> dict[str, object]:
    return {
        "id": case.id,
        "expected_passages": sorted(f"{name}:p{page}" for name, page in expected),
        "retrieved_passages": [
            {
                "evidence_id": result.evidence_id,
                "filename": result.filename,
                "page_number": result.page_number,
                "score": result.score,
            }
            for result in results
        ],
    }


def _page_count(content: bytes) -> int:
    """Use the existing PDF extraction path without making its private helper public."""
    return len(PdfReader(BytesIO(content)).pages)
