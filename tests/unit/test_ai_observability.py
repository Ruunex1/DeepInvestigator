"""Offline tests of mission and provider attempt instrumentation."""

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from deepinvestigator.api.app import create_app
from deepinvestigator.domain.models import (
    Evidence,
    Finding,
    MissionBudget,
    ToolResult,
    ToolResultStatus,
)
from deepinvestigator.llm.models import CompletionResponse, ToolCall, ToolDefinition
from deepinvestigator.llm.providers import BedrockProvider, MockLLMProvider, ProviderError
from deepinvestigator.observability import mission_id, request_id
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.services import missions
from deepinvestigator.services.missions import FileCheckpointStore, MissionService
from deepinvestigator.tools.registry import EchoObjectiveTool, ToolRegistry


@pytest.fixture
def events(monkeypatch):
    recorded = []
    monkeypatch.setattr(
        missions,
        "emit",
        lambda name, **fields: recorded.append((name, fields, request_id.get(), mission_id.get())),
    )
    return recorded


def test_mock_mission_tool_and_citation_events(events, tmp_path):
    service = MissionService(
        provider=MockLLMProvider(),
        tools=ToolRegistry([EchoObjectiveTool()]),
        checkpoint_store=FileCheckpointStore(tmp_path),
    )
    token = request_id.set("request-test")
    try:
        mission = service.submit("SENSITIVE_OBJECTIVE")
    finally:
        request_id.reset(token)
    terminal = [event for event in events if event[0] == "mission.completed"]
    assert len(terminal) == 1 and terminal[0][1]["status"] == "completed"
    assert terminal[0][2:] == ("request-test", str(mission.id))
    assert terminal[0][1]["duration_ms"] >= 0
    tool = next(event for event in events if event[0] == "tool.completed")
    assert tool[1]["status"] == "success" and tool[1]["duration_ms"] >= 0
    citation = next(event for event in events if event[0] == "citation.verification.completed")
    assert citation[1]["findings_checked"] == citation[1]["findings_removed"] == 0
    assert "SENSITIVE_OBJECTIVE" not in repr(events)
    assert all(event[1]["input_tokens"] is None for event in events if event[0] == "llm.completed")
    assert mission_id.get() is None


def test_retry_emits_one_event_per_attempt(events, tmp_path):
    class RetryProvider:
        calls = 0

        def complete(self, request):
            self.calls += 1
            if self.calls == 1:
                raise ProviderError("SENSITIVE_EXCEPTION", retryable=True)
            return CompletionResponse(
                content="SENSITIVE_COMPLETION",
                provider_name="test",
                input_tokens=0,
                output_tokens=2,
                inference_latency_ms=0,
            )

    service = MissionService(
        provider=RetryProvider(),
        tools=ToolRegistry([]),
        checkpoint_store=FileCheckpointStore(tmp_path),
    )
    mission = service.submit("SENSITIVE_PROMPT")
    attempts = [event[1] for event in events if event[0] == "llm.completed"]
    assert [a["attempt"] for a in attempts] == [1, 2]
    assert attempts[0]["status"] == "failure" and attempts[1]["status"] == "success"
    assert attempts[1]["input_tokens"] == 0 and attempts[1]["total_tokens"] == 2
    assert attempts[1]["inference_duration_ms"] == 0
    assert mission.budget.provider_retry_attempts == 1
    assert "SENSITIVE_" not in repr(events)


def test_budget_exhaustion_preserves_attempt_usage(events, tmp_path):
    class Provider:
        def complete(self, request):
            return CompletionResponse(
                content="x", provider_name="test", input_tokens=2, output_tokens=3
            )

    service = MissionService(
        provider=Provider(),
        tools=ToolRegistry([]),
        checkpoint_store=FileCheckpointStore(tmp_path),
        default_budget=MissionBudget(max_tokens=1),
    )
    mission = service.submit("test")
    attempts = [event[1] for event in events if event[0] == "llm.completed"]
    assert mission.status == "budget_exhausted" and len(attempts) == 1
    assert attempts[0]["total_tokens"] == 5
    assert attempts[0]["inference_duration_ms"] is None


def test_checkpoint_failure_cleans_mission_context(events, tmp_path, monkeypatch):
    store = FileCheckpointStore(tmp_path)
    service = MissionService(
        provider=MockLLMProvider(), tools=ToolRegistry([]), checkpoint_store=store
    )
    mission = service.create("test")
    monkeypatch.setattr(store, "save", lambda _: (_ for _ in ()).throw(OSError("SENSITIVE_ERROR")))
    with pytest.raises(OSError):
        service.run(mission.id)
    assert mission_id.get() is None
    assert len([event for event in events if event[0] == "mission.completed"]) == 1
    assert "SENSITIVE_ERROR" not in repr(events)


def test_failing_tool_event_is_sanitized_and_correlated(events, tmp_path):
    class Tool:
        definition = ToolDefinition(name="failing_tool", description="test", parameters={})

        def execute(self, arguments):
            return ToolResult(
                tool_name="failing_tool",
                status=ToolResultStatus.FAILURE,
                error="SENSITIVE_ERROR",
                output={"value": "SENSITIVE_OUTPUT"},
            )

    class Provider:
        calls = 0

        def complete(self, request):
            self.calls += 1
            if self.calls == 1:
                return CompletionResponse(
                    tool_calls=[
                        ToolCall(
                            id="1", name="failing_tool", arguments={"value": "SENSITIVE_INPUT"}
                        )
                    ]
                )
            return CompletionResponse(content="done")

    service = MissionService(
        provider=Provider(),
        tools=ToolRegistry([Tool()]),
        checkpoint_store=FileCheckpointStore(tmp_path),
    )
    token = request_id.set("req-tool")
    try:
        mission = service.submit("test")
    finally:
        request_id.reset(token)
    tool_events = [e for e in events if e[0] == "tool.completed"]
    assert len(tool_events) == 1
    assert (
        tool_events[0][1]["status"] == "failure" and tool_events[0][1]["error_type"] == "tool_error"
    )
    assert tool_events[0][1]["duration_ms"] >= 0
    assert tool_events[0][2:] == ("req-tool", str(mission.id))
    assert "SENSITIVE_" not in repr(tool_events)


def test_citation_counters_preserve_existing_rules(events, tmp_path):
    service = MissionService(
        provider=MockLLMProvider(),
        tools=ToolRegistry([]),
        checkpoint_store=FileCheckpointStore(tmp_path),
    )
    mission = service.create("test")
    mission.evidence = [
        Evidence(id="known", source="SENSITIVE_SOURCE", content="SENSITIVE_EVIDENCE")
    ]
    mission.findings = [
        Finding(statement="SENSITIVE_CLAIM_A", kind="fact", evidence_ids=["known"]),
        Finding(statement="SENSITIVE_CLAIM_B", kind="fact", evidence_ids=["missing"]),
    ]
    token = request_id.set("req-citation")
    try:
        result = service.run(mission.id)
    finally:
        request_id.reset(token)
    citation = [e for e in events if e[0] == "citation.verification.completed"]
    assert len(citation) == 1 and citation[0][2:] == ("req-citation", str(mission.id))
    assert (
        citation[0][1]["findings_checked"],
        citation[0][1]["findings_retained"],
        citation[0][1]["findings_removed"],
    ) == (2, 1, 1)
    semantic = [e for e in events if e[0] == "semantic.verification.completed"]
    assert len(semantic) == 1 and semantic[0][1]["abstained_count"] == 1
    assert result.findings == [] and "SENSITIVE_" not in repr(citation + semantic)


def test_fake_bedrock_attempt_usage_is_recorded(events, tmp_path):
    class Client:
        def converse(self, **kwargs):
            return {
                "output": {
                    "message": {"role": "assistant", "content": [{"text": "SENSITIVE_COMPLETION"}]}
                },
                "stopReason": "end_turn",
                "usage": {"inputTokens": 4, "outputTokens": 2},
                "metrics": {"latencyMs": 0},
            }

    service = MissionService(
        provider=BedrockProvider(region_name="eu-north-1", client=Client()),
        tools=ToolRegistry([]),
        model="fake-model",
        checkpoint_store=FileCheckpointStore(tmp_path),
    )
    service.submit("SENSITIVE_PROMPT")
    attempts = [e for e in events if e[0] == "llm.completed"]
    assert len(attempts) == 1
    fields = attempts[0][1]
    assert (
        fields["provider"],
        fields["input_tokens"],
        fields["output_tokens"],
        fields["total_tokens"],
        fields["inference_duration_ms"],
        fields["stop_reason"],
        fields["attempt"],
    ) == ("bedrock", 4, 2, 6, 0, "end_turn", 1)
    assert "SENSITIVE_" not in repr(attempts)


def test_unexpected_provider_exception_preserves_semantics_and_context(events, tmp_path):
    class Provider:
        def complete(self, request):
            raise RuntimeError("SENSITIVE_EXCEPTION")

    service = MissionService(
        provider=Provider(), tools=ToolRegistry([]), checkpoint_store=FileCheckpointStore(tmp_path)
    )
    mission = service.create("test")
    with pytest.raises(RuntimeError, match="SENSITIVE_EXCEPTION"):
        service.run(mission.id)
    terminal = [e for e in events if e[0] == "mission.completed"]
    assert len(terminal) == 1 and terminal[0][1]["status"] == "failure"
    assert terminal[0][1]["error_type"] == "mission_error" and mission_id.get() is None
    assert "SENSITIVE_EXCEPTION" not in repr(terminal)


def test_ingestion_and_retrieval_events_are_redacted(tmp_path, capsys):
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    pdf = BytesIO()
    writer.write(pdf)
    service = RetrievalService(extractor=lambda _: ["SENSITIVE_DOCUMENT temperature limit"])
    with TestClient(create_app(retrieval_service=service)) as client:
        headers = {"X-Request-ID": "req-rag"}
        ok = client.post(
            "/v1/documents",
            files={"file": ("SENSITIVE_FILENAME.pdf", pdf.getvalue(), "application/pdf")},
            headers=headers,
        )
        bad = client.post(
            "/v1/documents",
            files={"file": ("SENSITIVE_FILENAME.txt", b"bad", "text/plain")},
            headers=headers,
        )
        search = client.get(
            "/v1/documents/search",
            params={"query": "SENSITIVE_DOCUMENT", "limit": 2},
            headers=headers,
        )
    assert ok.status_code == 200 and bad.status_code == 422 and search.status_code == 200
    output = capsys.readouterr().out
    assert "SENSITIVE_" not in output
    import json

    records = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    ingestion = [e for e in records if e["event"] == "document.ingestion.completed"]
    retrieval = [e for e in records if e["event"] == "retrieval.completed"]
    assert [e["status"] for e in ingestion] == ["success", "failure"]
    assert ingestion[0]["chunk_count"] == ok.json()["chunk_count"] == 1
    assert all(
        e["storage_backend"] == "upload" and e["request_id"] == "req-rag" and e["duration_ms"] >= 0
        for e in ingestion
    )
    assert (
        len(retrieval) == 1
        and retrieval[0]["requested_top_k"] == 2
        and retrieval[0]["retrieved_count"] == 1
    )
    assert retrieval[0]["request_id"] == "req-rag" and retrieval[0]["duration_ms"] >= 0


def test_retrieval_failure_event_is_redacted(capsys):
    class BrokenRetrieval(RetrievalService):
        def search(self, query, limit=5):
            raise RuntimeError("SENSITIVE_EXCEPTION")

    with TestClient(
        create_app(retrieval_service=BrokenRetrieval()), raise_server_exceptions=False
    ) as client:
        response = client.get(
            "/v1/documents/search",
            params={"query": "SENSITIVE_QUERY", "limit": 3},
            headers={"X-Request-ID": "req-fail"},
        )
    assert response.status_code == 500
    import json

    output = capsys.readouterr().out
    assert "SENSITIVE_" not in output
    records = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    event = next(e for e in records if e["event"] == "retrieval.completed")
    assert event["status"] == "failure" and event["requested_top_k"] == 3
    assert event["request_id"] == "req-fail" and event["duration_ms"] >= 0
