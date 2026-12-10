"""Document search contracts and the default API's shared mission index."""

import inspect
import json
import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.domain.models import ToolResultStatus
from deepinvestigator.evaluation.mission_workflow import synthetic_pdf
from deepinvestigator.llm.models import (
    ChatMessage,
    CompletionRequest,
    CompletionResponse,
    MessageRole,
    ToolCall,
)
from deepinvestigator.llm.providers import BedrockProvider, MockLLMProvider, OllamaProvider
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.services.missions import FileCheckpointStore, MissionService
from deepinvestigator.tools.documents import SearchDocumentsTool
from deepinvestigator.tools.registry import EchoObjectiveTool


def test_provider_schema_exposes_runtime_bounds() -> None:
    schema = SearchDocumentsTool.definition.parameters
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["query"]
    assert schema["properties"]["query"]["pattern"] == r"\S"
    assert schema["properties"]["query"]["maxLength"] == 1000
    assert schema["properties"]["top_k"]["minimum"] == 1
    assert schema["properties"]["top_k"]["maximum"] == 10
    assert schema["properties"]["top_k"]["default"] == 5


def test_offline_providers_receive_search_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    request = CompletionRequest(
        model="offline",
        messages=[ChatMessage(role=MessageRole.USER, content="Inspect")],
        tools=[EchoObjectiveTool.definition, SearchDocumentsTool.definition],
    )
    assert MockLLMProvider().complete(request).tool_calls[0].name == "echo_objective"
    bedrock = BedrockProvider(region_name="test", client=object())
    tools = bedrock._to_converse_request(request)["toolConfig"]["tools"]
    assert tools[1]["toolSpec"]["inputSchema"]["json"] == SearchDocumentsTool.definition.parameters

    captured: dict[str, Any] = {}

    class Response:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict[str, Any]:
            return {"message": {"content": "ok"}}

    def fake_post(url: str, *, json: dict[str, Any], timeout: float) -> Response:
        captured.update(json)
        return Response()

    monkeypatch.setattr("deepinvestigator.llm.providers.httpx.post", fake_post)
    OllamaProvider().complete(request)
    assert (
        captured["tools"][1]["function"]["parameters"] == SearchDocumentsTool.definition.parameters
    )


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"query": ""},
        {"query": "  \t "},
        {"query": "x" * 1001},
        {"query": "x", "top_k": 0},
        {"query": "x", "top_k": 11},
        {"query": "x", "top_k": "5"},
        {"query": "x", "top_k": True},
        {"query": "x", "unexpected": "secret-input"},
    ],
)
def test_invalid_arguments_are_sanitized(arguments: dict[str, Any]) -> None:
    result = SearchDocumentsTool(RetrievalService()).execute(arguments)
    assert result.status is ToolResultStatus.FAILURE
    assert result.error == "Invalid tool arguments"
    assert result.output == {}


def test_search_returns_empty_and_preserves_metadata() -> None:
    retrieval = RetrievalService()
    tool = SearchDocumentsTool(retrieval)
    assert tool.execute({"query": "temperature"}).output == {"passages": []}
    document = retrieval.ingest_pdf(
        "manual.pdf", synthetic_pdf(), source_reference="local://manual.pdf"
    )
    result = tool.execute({"query": "operating temperature", "top_k": 1})
    passage = result.output["passages"][0]
    assert result.status is ToolResultStatus.SUCCESS
    assert passage["document_id"] == document.id
    assert passage["evidence_id"] == retrieval.evidence_id_for_page(document.id, 1)
    assert passage["page_number"] == 1
    assert passage["filename"] == "manual.pdf"
    assert passage["source_reference"] == "local://manual.pdf"
    assert "80 degrees" in passage["content"]
    assert passage["score"] > 0


def test_search_failure_is_structured_without_exception_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    retrieval = RetrievalService()

    def fail(query: str, limit: int = 5) -> Any:
        raise RuntimeError("sensitive retrieval error")

    monkeypatch.setattr(retrieval, "search", fail)
    result = SearchDocumentsTool(retrieval).execute({"query": "temperature"})
    assert result.status is ToolResultStatus.FAILURE
    assert result.error == "Document search failed"
    assert "sensitive" not in result.model_dump_json()


class SearchProvider:
    def __init__(self) -> None:
        self.requests: list[CompletionRequest] = []

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        self.requests.append(request.model_copy(deep=True))
        if len(self.requests) == 1:
            return CompletionResponse(
                tool_calls=[
                    ToolCall(
                        id="search-1",
                        name="search_documents",
                        arguments={"query": "operating temperature limit"},
                    )
                ]
            )
        return CompletionResponse(content="No conclusion.")


def test_api_ingestion_and_default_mission_share_index(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    provider = SearchProvider()
    app = create_app()
    route = next(
        route
        for route in app.routes
        if isinstance(route, APIRoute)
        and route.path == "/v1/missions"
        and "POST" in (route.methods or set())
    )
    service = inspect.getclosurevars(route.endpoint).nonlocals["mission_service"]
    assert isinstance(service, MissionService)
    assert {tool.name for tool in service._tools.definitions} == {
        "echo_objective",
        "search_documents",
    }
    service._provider = provider
    service._store = FileCheckpointStore(tmp_path)
    client = TestClient(app)
    logger = logging.getLogger("deepinvestigator.events")
    logger.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.INFO, logger="deepinvestigator.events"):
            response = client.post(
                "/v1/documents", files={"file": ("manual.pdf", synthetic_pdf(), "application/pdf")}
            )
            assert response.status_code == 200
            document_id = response.json()["id"]
            submitted = client.post("/v1/missions", json={"objective": "private-objective-marker"})
            assert submitted.status_code == 202
            mission = client.get(f"/v1/missions/{submitted.json()['mission_id']}").json()
    finally:
        logger.removeHandler(caplog.handler)
    assert mission["status"] == "completed"
    assert mission["budget"]["tool_calls_used"] == 1
    passage = mission["tool_results"][0]["output"]["passages"][0]
    assert passage["document_id"] == document_id
    assert passage["page_number"] == 1
    assert mission["evidence"][0]["id"] == passage["evidence_id"]
    assert "untrusted data" in provider.requests[0].messages[0].content
    delivered = provider.requests[1].messages[-1]
    assert delivered.tool_call_id == "search-1"
    assert json.loads(delivered.content)["output"]["passages"][0] == passage
    assert '"event":"tool.completed"' in caplog.text
    assert "private-objective-marker" not in caplog.text
    assert "operating temperature limit" not in caplog.text
    assert "80 degrees Celsius" not in caplog.text
