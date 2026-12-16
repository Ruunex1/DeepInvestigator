"""Offline reranking contracts; no neural imports or inference."""

import inspect
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.llm.models import CompletionRequest, CompletionResponse, ToolCall
from deepinvestigator.retrieval.config import create_retrieval_service
from deepinvestigator.retrieval.models import RetrievedPassage
from deepinvestigator.retrieval.reranking import RerankingError, rerank
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.services.missions import FileCheckpointStore
from deepinvestigator.tools.documents import SearchDocumentsTool


class Fake:
    identity = "fake"

    def __init__(self, scores: list[float] | None = None) -> None:
        self.scores = scores
        self.seen: list[str] = []

    def score_many(self, query: str, passages: Sequence[str]) -> list[float]:
        self.seen = list(passages)
        return self.scores if self.scores is not None else list(range(len(passages)))


@pytest.mark.parametrize("mode", ["dense", "sparse", "hybrid"])
def test_depth_topk_provenance_and_tool(mode: str) -> None:
    fake = Fake()
    service = RetrievalService(
        extractor=lambda _: ["pump " + str(i) for i in range(25)], mode=mode, reranker=fake
    )
    service.ingest_pdf("manual.pdf", b"pdf", source_reference="local://manual")
    result = service.search("pump", 5)
    assert len(fake.seen) == 20
    assert len(result) == len({p.evidence_id for p in result}) == 5
    assert result[0].reranker_score == 19
    assert result[0].source_reference == "local://manual"
    assert RetrievedPassage.model_validate_json(result[0].model_dump_json()) == result[0]
    tool = SearchDocumentsTool(service).execute({"query": "pump", "top_k": 5})
    assert tool.output["passages"] == [p.model_dump(mode="json") for p in result]


def test_ties_negative_logits_dedup_empty() -> None:
    service = RetrievalService(extractor=lambda _: ["pump", "pump two"])
    service.ingest_pdf("manual.pdf", b"pdf")
    candidates = service.search("pump")
    fake = Fake([-2.0, -2.0])
    result = rerank(fake, "pump", [*candidates, candidates[0]])
    assert [p.evidence_id for p in result] == [p.evidence_id for p in candidates]
    assert result[0].score == candidates[0].score
    assert result[0].reranker_score == -2
    fake.seen = []
    assert rerank(fake, "pump", []) == []
    assert fake.seen == []


@pytest.mark.parametrize("scores", [[float("nan")], [float("inf")], []])
def test_invalid_scores(scores: list[float]) -> None:
    service = RetrievalService(extractor=lambda _: ["pump"], reranker=Fake(scores))
    service.ingest_pdf("manual.pdf", b"pdf")
    with pytest.raises(RerankingError):
        service.search("pump")


def test_configuration_default_and_invalid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPINVESTIGATOR_RERANKER", raising=False)
    assert create_retrieval_service().reranker is None
    monkeypatch.setenv("DEEPINVESTIGATOR_RERANKER", "invalid")
    with pytest.raises(ValueError):
        create_retrieval_service()


def test_backend_failure_and_api() -> None:
    from fastapi.testclient import TestClient

    from deepinvestigator.api.app import create_app

    class Broken(Fake):
        def score_many(self, query: str, passages: Sequence[str]) -> list[float]:
            raise RuntimeError("backend unavailable")

    service = RetrievalService(extractor=lambda _: ["pump"], reranker=Fake([-3.0]))
    service.ingest_pdf("manual.pdf", b"pdf")
    client = TestClient(create_app(retrieval_service=service))
    response = client.get("/v1/documents/search", params={"query": "pump"})
    assert response.status_code == 200
    assert response.json()[0]["reranker_score"] == -3
    service.reranker = Broken()
    assert client.get("/v1/documents/search", params={"query": "pump"}).status_code == 503
    assert SearchDocumentsTool(service).execute({"query": "pump"}).error is not None


def test_missing_snapshot_and_optional_import_isolation(tmp_path) -> None:
    import subprocess
    import sys

    from deepinvestigator.retrieval.cross_encoder import CrossEncoderReranker

    with pytest.raises(RerankingError):
        CrossEncoderReranker(tmp_path)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from deepinvestigator.retrieval.config import create_retrieval_service; "
            "import sys; create_retrieval_service(); assert 'torch' not in sys.modules; "
            "assert 'transformers' not in sys.modules",
        ],
        check=True,
    )


def test_reranker_checkpoint(tmp_path: Path) -> None:
    service = RetrievalService(
        mode="sparse", extractor=lambda content: [content.decode()], reranker=Fake([-2.0])
    )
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

    assert restored.tool_results[0].output["passages"][0]["reranker_score"] == -2
