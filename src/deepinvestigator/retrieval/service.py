"""Safe, in-memory PDF ingestion and deterministic dense retrieval."""

import hashlib
import math
import re
from collections.abc import Callable, Sequence
from io import BytesIO
from typing import Protocol

from pypdf import PdfReader

from deepinvestigator.retrieval.models import DocumentChunk, IngestedDocument, RetrievedPassage
from deepinvestigator.retrieval.reranking import Reranker, RerankingError, rerank
from deepinvestigator.retrieval.sparse import SPARSE_VERSION, BM25Index, reciprocal_rank_fusion

TOKEN_PATTERN = re.compile(r"[a-z0-9]{2,}")
CHUNKING_VERSION = "word-window-v1"
EMBEDDING_MODEL_VERSION = "hashing-dense-v1"


class IngestionError(ValueError):
    """A PDF cannot safely be accepted into the local corpus."""


class EmbeddingError(RuntimeError):
    """The configured encoder failed or returned an incompatible vector."""


class EmbeddingEncoder(Protocol):
    identity: str
    dimensions: int

    def embed_many(self, texts: Sequence[str]) -> list[list[float]]: ...


class HashingDenseEmbedder:
    """Offline dense-vector baseline with a fixed, reproducible feature space.

    It deliberately avoids downloading a model during tests. Replace this port
    with a Sentence Transformer adapter when semantic benchmarks justify it.
    """

    def __init__(self, dimensions: int = 256) -> None:
        if dimensions < 1:
            raise ValueError("Embedding dimensions must be positive")
        self.identity = EMBEDDING_MODEL_VERSION
        self.dimensions = dimensions

    def embed_many(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.embed(text) for text in texts]

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in TOKEN_PATTERN.findall(text.lower()):
            digest = hashlib.sha256(token.encode()).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 else -1.0
            vector[index] += sign
        magnitude = math.sqrt(sum(value * value for value in vector))
        return [value / magnitude for value in vector] if magnitude else vector


class RetrievalService:
    """Owns document IDs, chunks, and a small local vector index."""

    def __init__(
        self,
        *,
        extractor: Callable[[bytes], list[str]] | None = None,
        embedder: EmbeddingEncoder | None = None,
        mode: str = "dense",
        reranker: Reranker | None = None,
        candidate_depth: int = 20,
        max_file_bytes: int = 10 * 1024 * 1024,
        chunk_words: int = 80,
    ) -> None:
        self._extractor = extractor or _extract_pdf_pages
        if mode not in {"dense", "sparse", "hybrid"}:
            raise ValueError("Retrieval mode must be dense, sparse or hybrid")
        if candidate_depth < 1:
            raise ValueError("Candidate depth must be positive")
        self.reranker = reranker
        self.candidate_depth = candidate_depth
        self.mode = mode
        self._embedder = (embedder or HashingDenseEmbedder()) if mode != "sparse" else None
        self._max_file_bytes = max_file_bytes
        self._chunk_words = chunk_words
        self._documents: dict[str, IngestedDocument] = {}
        self._chunks: list[DocumentChunk] = []
        self._vectors: dict[str, list[float]] = {}
        self._sparse = BM25Index()
        self._index_identity: tuple[str, int] | None = None

    @property
    def embedding_identity(self) -> str:
        return self._embedder.identity if self._embedder is not None else SPARSE_VERSION

    @property
    def embedding_dimensions(self) -> int:
        return self._embedder.dimensions if self._embedder is not None else 0

    def _check_index(self) -> tuple[str, int]:
        identity = (self.embedding_identity, self.embedding_dimensions)
        if self._index_identity is not None and identity != self._index_identity:
            raise EmbeddingError("Index embedding backend or dimensions changed; re-index required")
        return identity

    def _encode(self, texts: Sequence[str]) -> list[list[float]]:
        if self._embedder is None:
            raise EmbeddingError("Dense embedding unavailable in sparse mode")
        try:
            vectors = self._embedder.embed_many(texts)
            if len(vectors) != len(texts):
                raise ValueError("Unexpected embedding batch size")
            for vector in vectors:
                if len(vector) != self.embedding_dimensions or not all(
                    isinstance(value, (int, float)) and math.isfinite(value) for value in vector
                ):
                    raise ValueError("Invalid embedding vector")
                norm = math.sqrt(sum(value * value for value in vector))
                if not 0.999 <= norm <= 1.001 and not (
                    norm == 0 and self.embedding_identity == EMBEDDING_MODEL_VERSION
                ):
                    raise ValueError("Embedding vector must be L2-normalized and nonzero")
            return vectors
        except Exception as error:
            raise EmbeddingError("Embedding encoding failed or returned invalid vectors") from error

    def ingest_pdf(
        self, filename: str, content: bytes, *, source_reference: str | None = None
    ) -> IngestedDocument:
        """Validate, hash, extract, and idempotently index one PDF byte payload."""
        if not filename.lower().endswith(".pdf"):
            raise IngestionError("Only PDF uploads are supported")
        if not content or len(content) > self._max_file_bytes:
            raise IngestionError("PDF size is invalid")
        identity = self._check_index()
        content_hash = hashlib.sha256(content).hexdigest()
        if content_hash in self._documents:
            return self._documents[content_hash]
        try:
            pages = self._extractor(content)
        except Exception as error:
            raise IngestionError("PDF text extraction failed") from error
        document = IngestedDocument(
            id=content_hash[:24],
            filename=_safe_filename(filename),
            content_hash=content_hash,
            chunk_count=0,
            ingestion_status="indexed",
            source_reference=source_reference,
        )
        chunks = _chunk_pages(document, pages, self._chunk_words)
        if self.mode != "sparse":
            vectors = self._encode([chunk.content for chunk in chunks])
            self._vectors.update(zip((chunk.id for chunk in chunks), vectors, strict=True))
        for chunk in chunks:
            self._sparse.add(chunk.id, chunk.content)
        self._index_identity = identity
        document.chunk_count = len(chunks)
        self._documents[content_hash] = document
        self._chunks.extend(chunks)
        return document

    def search(self, query: str, limit: int = 5) -> list[RetrievedPassage]:
        """Return ranked, source-attributed passages for a non-empty query."""
        if not query.strip():
            raise ValueError("Query must not be empty")
        if not 1 <= limit <= 20:
            raise ValueError("Limit must be between 1 and 20")
        self._check_index()
        if not self._chunks:
            return []
        depth = max(self.candidate_depth, limit) if self.reranker else limit
        candidates = self._candidates(query, depth)
        if self.reranker is None:
            return candidates[:limit]
        try:
            return rerank(self.reranker, query, candidates)[:limit]
        except RerankingError:
            raise
        except Exception as error:
            raise RerankingError("Reranking failed") from error

    def _candidates(self, query: str, limit: int) -> list[RetrievedPassage]:
        if self.mode == "sparse":
            return self._search_sparse(query, limit)
        if self.mode == "hybrid":
            depth = max(20, limit)
            return reciprocal_rank_fusion(
                self._search_dense(query, depth), self._search_sparse(query, depth), limit
            )
        return self._search_dense(query, limit)

    def _search_dense(self, query: str, limit: int) -> list[RetrievedPassage]:
        query_vector = self._encode([query])[0]
        scored_chunks = [
            (chunk, _dot(query_vector, self._vectors[chunk.id])) for chunk in self._chunks
        ]
        ranked = sorted(
            (
                (chunk, score)
                for chunk, score in scored_chunks
                if self.embedding_identity != EMBEDDING_MODEL_VERSION or score > 0
            ),
            key=lambda item: item[1],
            reverse=True,
        )[:limit]
        return self._passages(ranked)

    def _search_sparse(self, query: str, limit: int) -> list[RetrievedPassage]:
        ranked = sorted(
            ((chunk, self._sparse.score(chunk.id, query)) for chunk in self._chunks),
            key=lambda item: (-item[1], item[0].id),
        )
        return self._passages([(chunk, score) for chunk, score in ranked if score > 0][:limit])

    def _passages(self, ranked: list[tuple[DocumentChunk, float]]) -> list[RetrievedPassage]:
        documents = {document.id: document for document in self._documents.values()}
        return [
            RetrievedPassage(
                evidence_id=chunk.id,
                document_id=chunk.document_id,
                filename=documents[chunk.document_id].filename,
                page_number=chunk.page_number,
                content=chunk.content,
                score=score,
                source_reference=documents[chunk.document_id].source_reference,
            )
            for chunk, score in ranked
        ]

    def evidence_id_for_page(self, document_id: str, page_number: int) -> str:
        """Return a pre-query gold evidence ID for a document page.

        Evaluation code uses this to define a label from the indexed corpus,
        rather than selecting it from a successful retrieval result.
        """
        for chunk in self._chunks:
            if chunk.document_id == document_id and chunk.page_number == page_number:
                return chunk.id
        raise LookupError(f"No indexed chunk exists for document {document_id} page {page_number}")


def _extract_pdf_pages(content: bytes) -> list[str]:
    reader = PdfReader(BytesIO(content))
    return [page.extract_text() or "" for page in reader.pages]


def _chunk_pages(
    document: IngestedDocument, pages: list[str], chunk_words: int
) -> list[DocumentChunk]:
    chunks: list[DocumentChunk] = []
    for page_number, page in enumerate(pages, start=1):
        words = page.split()
        for start in range(0, len(words), chunk_words):
            text = " ".join(words[start : start + chunk_words]).strip()
            if not text:
                continue
            chunk_id = hashlib.sha256(
                f"{document.content_hash}:{page_number}:{start}:{CHUNKING_VERSION}".encode()
            ).hexdigest()[:24]
            chunks.append(
                DocumentChunk(
                    id=chunk_id,
                    document_id=document.id,
                    content_hash=document.content_hash,
                    chunking_version=CHUNKING_VERSION,
                    page_number=page_number,
                    start_character=start,
                    content=text,
                )
            )
    return chunks


def _safe_filename(filename: str) -> str:
    return filename.replace("\\", "/").split("/")[-1][:255]


def _dot(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))
