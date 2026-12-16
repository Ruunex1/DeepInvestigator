"""Offline BM25, RRF and shared-application contract tests."""

import inspect
import math
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import ValidationError

from deepinvestigator.api.app import create_app
from deepinvestigator.domain.models import Evidence, ToolResultStatus
from deepinvestigator.evaluation.mission_workflow import synthetic_pdf
from deepinvestigator.llm.models import CompletionRequest, CompletionResponse, ToolCall
from deepinvestigator.retrieval.config import create_retrieval_service
from deepinvestigator.retrieval.models import RetrievedPassage
from deepinvestigator.retrieval.service import EmbeddingError, RetrievalService
from deepinvestigator.retrieval.sparse import BM25Index, reciprocal_rank_fusion, tokenize
from deepinvestigator.services.grounding import collect_document_evidence
from deepinvestigator.services.missions import FileCheckpointStore
from deepinvestigator.tools.documents import SearchDocumentsTool


class Encoder:
    identity = "fake-v1"
    dimensions = 2

    def __init__(self) -> None:
        self.fail = False
        self.queries: list[str] = []

    def embed_many(self, texts: Sequence[str]) -> list[list[float]]:
        if self.fail:
            raise RuntimeError("backend failed")
        self.queries.extend(texts)
        return [[1.0, 0.0] if "target" in text else [0.0, 1.0] for text in texts]


def passage(evidence_id: str) -> RetrievedPassage:
    return RetrievedPassage(
        evidence_id=evidence_id,
        document_id="doc",
        filename="manual.pdf",
        page_number=1,
        content="content",
        score=0.5,
        source_reference="local://manual.pdf",
    )


def test_tokenization_and_independent_bm25_expectation() -> None:
    assert tokenize("E-STOP_42 fault P-104 12.5bar 24V mm/s") == [
        "e-stop_42",
        "fault",
        "p-104",
        "12.5bar",
        "24v",
        "mm/s",
    ]
    index = BM25Index()
    index.add("a", "pump pump fault")
    index.add("b", "valve fault")
    idf = math.log1p(1.5 / 1.5)
    expected = idf * (2 * 2.5) / (2 + 1.5 * (0.25 + 0.75 * 3 / 2.5))
    assert index.score("a", "pump pump") == pytest.approx(expected)
    assert index.score("b", "pump") == 0
    assert index.score("a", "") == 0
    assert BM25Index().document_count == 0
    index.add("a", "changed")
    assert index.document_count == 2
    assert index.total_length == 5
    assert index.document_frequencies["pump"] == 1
    index.add("c", "pump")
    assert index.document_count == 3
    assert index.document_frequencies["pump"] == 2


def test_rrf_deduplication_ties_and_empty_lists() -> None:
    fused = reciprocal_rank_fusion([passage("b"), passage("a")], [passage("a"), passage("b")], 5)
    assert [item.evidence_id for item in fused] == ["a", "b"]
    assert fused[0].score == pytest.approx(1 / 61 + 1 / 62)
    assert fused[0].source_reference == "local://manual.pdf"
    assert reciprocal_rank_fusion([], [], 3) == []
    assert [item.evidence_id for item in reciprocal_rank_fusion([], [passage("z")], 1)] == ["z"]
    assert len(reciprocal_rank_fusion([passage("a"), passage("a")], [], 5)) == 1


def test_sparse_exact_match_stats_and_no_neural_encoder() -> None:
    encoder = Encoder()
    service = RetrievalService(
        mode="sparse", embedder=encoder, extractor=lambda _: ["E-STOP_42 24V"]
    )
    document = service.ingest_pdf("manual.pdf", b"pdf", source_reference="local://manual.pdf")
    service.ingest_pdf("duplicate.pdf", b"pdf")
    assert service._sparse.document_count == 1
    assert not encoder.queries
    result = service.search("e-stop_42", 1)[0]
    assert result.document_id == document.id
    assert result.source_reference == "local://manual.pdf"
    assert result.evidence_id == service.evidence_id_for_page(document.id, 1)
    assert service.search("unknown-code") == []
    with pytest.raises(ValueError, match="empty"):
        service.search(" ")
    assert RetrievalService(mode="sparse").search("code") == []


def test_hybrid_candidate_depth_top_k_and_backend_failure() -> None:
    encoder = Encoder()
    service = RetrievalService(
        mode="hybrid",
        embedder=encoder,
        extractor=lambda _: [" ".join(f"chunk-{i} target" for i in range(25))],
        chunk_words=2,
    )
    service.ingest_pdf("manual.pdf", b"pdf")
    assert service._sparse.document_count == 25
    assert len(service._search_sparse("target", 20)) == 20
    assert len(service.search("target", 3)) == 3
    assert service.search("no-match", 3)  # Dense branch remains available.
    encoder.fail = True
    with pytest.raises(EmbeddingError):
        service.search("target")


def test_hybrid_passes_full_candidate_depth(monkeypatch: pytest.MonkeyPatch) -> None:
    service = RetrievalService(mode="hybrid", extractor=lambda _: ["target"])
    service.ingest_pdf("manual.pdf", b"pdf")
    depths: list[int] = []

    def dense(query: str, limit: int) -> list[RetrievedPassage]:
        depths.append(limit)
        return [passage("a")]

    def sparse(query: str, limit: int) -> list[RetrievedPassage]:
        depths.append(limit)
        return [passage("a")]

    monkeypatch.setattr(service, "_search_dense", dense)
    monkeypatch.setattr(service, "_search_sparse", sparse)
    assert len(service.search("target", 3)) == 1
    assert depths == [20, 20]


def test_configuration_default_sparse_independence_and_api_tool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEEPINVESTIGATOR_RETRIEVAL_MODE", raising=False)
    assert create_retrieval_service().mode == "dense"
    monkeypatch.setenv("DEEPINVESTIGATOR_RETRIEVAL_MODE", "sparse")
    monkeypatch.setenv("DEEPINVESTIGATOR_EMBEDDING_BACKEND", "invalid")
    service = create_retrieval_service()
    assert service.embedding_identity == "bm25-okapi-v1"
    service = RetrievalService(mode="sparse", extractor=lambda _: ["E-STOP_42 24V"])
    client = TestClient(create_app(retrieval_service=service))
    response = client.post(
        "/v1/documents", files={"file": ("manual.pdf", b"pdf", "application/pdf")}
    )
    assert response.status_code == 200
    result = client.get("/v1/documents/search", params={"query": "E-STOP_42"})
    assert result.status_code == 200
    evidence_id = result.json()[0]["evidence_id"]
    tool = SearchDocumentsTool(service).execute({"query": "E-STOP_42"})
    assert tool.status is ToolResultStatus.SUCCESS
    assert tool.output["passages"][0]["evidence_id"] == evidence_id
    monkeypatch.setenv("DEEPINVESTIGATOR_RETRIEVAL_MODE", "unknown")
    with pytest.raises(ValueError, match="RETRIEVAL_MODE"):
        create_retrieval_service()


def test_app_created_sparse_service_is_shared_with_mission_tool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEEPINVESTIGATOR_RETRIEVAL_MODE", "sparse")
    monkeypatch.setenv("DEEPINVESTIGATOR_EMBEDDING_BACKEND", "invalid")
    app = create_app()
    client = TestClient(app)
    ingested = client.post(
        "/v1/documents", files={"file": ("manual.pdf", synthetic_pdf(), "application/pdf")}
    )
    assert ingested.status_code == 200
    route = next(
        route
        for route in app.routes
        if isinstance(route, APIRoute) and route.path == "/v1/missions"
    )
    mission_service = inspect.getclosurevars(route.endpoint).nonlocals["mission_service"]
    result = mission_service._tools.execute(
        ToolCall(id="s", name="search_documents", arguments={"query": "temperature"})
    )
    assert result.status is ToolResultStatus.SUCCESS
    assert result.output["passages"][0]["document_id"] == ingested.json()["id"]


def test_bm25_score_above_one_survives_api_mission_and_checkpoint(tmp_path: Path) -> None:
    service = RetrievalService(mode="sparse", extractor=lambda content: [content.decode()])
    app = create_app(retrieval_service=service)
    client = TestClient(app)
    for number, content in enumerate(("rare-code", "other-one", "other-two", "other-three")):
        response = client.post(
            "/v1/documents",
            files={"file": (f"manual-{number}.pdf", content.encode(), "application/pdf")},
        )
        assert response.status_code == 200
    passage = client.get("/v1/documents/search", params={"query": "rare-code"}).json()[0]
    assert passage["score"] > 1
    route = next(
        route
        for route in app.routes
        if isinstance(route, APIRoute) and route.path == "/v1/missions"
    )
    mission_service = inspect.getclosurevars(route.endpoint).nonlocals["mission_service"]

    class SearchProvider:
        def __init__(self) -> None:
            self.calls = 0

        def complete(self, request: CompletionRequest) -> CompletionResponse:
            self.calls += 1
            if self.calls == 1:
                return CompletionResponse(
                    tool_calls=[
                        ToolCall(
                            id="search", name="search_documents", arguments={"query": "rare-code"}
                        )
                    ]
                )
            return CompletionResponse(content="No conclusion.")

    mission_service._provider = SearchProvider()
    mission_service._store = FileCheckpointStore(tmp_path)
    submitted = client.post("/v1/missions", json={"objective": "Find the rare code."})
    assert submitted.status_code == 202
    mission_id = submitted.json()["mission_id"]
    mission = client.get(f"/v1/missions/{mission_id}").json()
    assert mission["tool_results"][0]["output"]["passages"][0]["score"] == passage["score"]
    assert mission["evidence"][0]["retrieval_score"] == passage["score"]
    restored = FileCheckpointStore(tmp_path).load(UUID(mission_id))
    assert restored.evidence[0].retrieval_score == passage["score"]
    assert restored.tool_results[0].output["passages"][0]["score"] == passage["score"]


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_retrieval_scores_are_rejected(invalid: float) -> None:
    raw = passage("e1").model_dump()
    raw["score"] = invalid
    with pytest.raises(ValidationError):
        RetrievedPassage.model_validate(raw)
    with pytest.raises(ValidationError):
        Evidence(id="e1", source="manual", content="text", retrieval_score=invalid)
    from deepinvestigator.domain.models import ToolResult

    evidence: list[Evidence] = []
    result = ToolResult(
        tool_name="search_documents", status=ToolResultStatus.SUCCESS, output={"passages": [raw]}
    )
    assert collect_document_evidence(evidence, result)
    assert evidence == []
