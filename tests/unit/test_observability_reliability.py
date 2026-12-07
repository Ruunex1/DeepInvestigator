"""Regression tests for telemetry on exceptional execution paths."""

import json

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.llm.models import CompletionResponse
from deepinvestigator.llm.providers import (
    BedrockProvider,
    MockLLMProvider,
    OllamaProvider,
    ProviderError,
)
from deepinvestigator.observability import mission_id
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.services import missions
from deepinvestigator.services.missions import FileCheckpointStore, MissionService
from deepinvestigator.tools.registry import ToolRegistry


def test_unexpected_provider_exception_emits_one_attempt(monkeypatch, tmp_path):
    events = []
    monkeypatch.setattr(missions, "emit", lambda name, **fields: events.append((name, fields)))

    class Broken:
        def complete(self, request):
            raise RuntimeError("SENSITIVE_PROVIDER")

    service = MissionService(
        provider=Broken(), tools=ToolRegistry([]), checkpoint_store=FileCheckpointStore(tmp_path)
    )
    with pytest.raises(RuntimeError, match="SENSITIVE_PROVIDER"):
        service.submit("test")
    attempts = [fields for name, fields in events if name == "llm.completed"]
    assert len(attempts) == 1 and attempts[0]["status"] == "failure"
    assert attempts[0]["provider"] == "other" and "SENSITIVE_PROVIDER" not in repr(attempts)


def test_unexpected_ingestion_exception_emits_one_failure(capsys):
    class Broken(RetrievalService):
        def ingest_pdf(self, filename, content, *, source_reference=None):
            raise RuntimeError("SENSITIVE_INGESTION")

    with TestClient(
        create_app(retrieval_service=Broken()), raise_server_exceptions=False
    ) as client:
        response = client.post(
            "/v1/documents", files={"file": ("x.pdf", b"pdf", "application/pdf")}
        )
    assert response.status_code == 500
    output = capsys.readouterr().out
    events = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    attempts = [e for e in events if e["event"] == "document.ingestion.completed"]
    assert len(attempts) == 1 and attempts[0]["status"] == "failure"
    assert "chunk_count" not in attempts[0] and "SENSITIVE_INGESTION" not in output


def test_final_checkpoint_failure_reports_persistence_failure(monkeypatch, tmp_path):
    events = []
    monkeypatch.setattr(missions, "emit", lambda name, **fields: events.append((name, fields)))

    class FinalFailure(FileCheckpointStore):
        def save(self, mission):
            if mission.status == "completed":
                raise OSError("SENSITIVE_CHECKPOINT")
            super().save(mission)

    service = MissionService(
        provider=MockLLMProvider(), tools=ToolRegistry([]), checkpoint_store=FinalFailure(tmp_path)
    )
    mission = service.create("test")
    with pytest.raises(OSError, match="SENSITIVE_CHECKPOINT"):
        service.run(mission.id)
    terminal = [fields for name, fields in events if name == "mission.completed"]
    assert len(terminal) == 1 and terminal[0]["status"] == "completed"
    assert terminal[0]["persistence_status"] == "failure"
    assert terminal[0]["error_type"] == "checkpoint_error"
    assert mission.status == "completed" and mission_id.get() is None
    assert "SENSITIVE_CHECKPOINT" not in repr(terminal)


def test_bedrock_success_and_failure_use_same_provider(monkeypatch, tmp_path):
    events = []
    monkeypatch.setattr(missions, "emit", lambda name, **fields: events.append((name, fields)))

    class Client:
        def __init__(self, fail):
            self.fail = fail

        def converse(self, **kwargs):
            if self.fail:
                raise ClientError({"Error": {"Code": "AccessDeniedException"}}, "Converse")
            return {
                "output": {"message": {"role": "assistant", "content": [{"text": "ok"}]}},
                "stopReason": "end_turn",
                "usage": {"inputTokens": 0, "outputTokens": 1},
                "metrics": {"latencyMs": 0},
            }

    for fail in (False, True):
        service = MissionService(
            provider=BedrockProvider(region_name="eu-north-1", client=Client(fail)),
            tools=ToolRegistry([]),
            checkpoint_store=FileCheckpointStore(tmp_path),
        )
        service.submit("test")
    attempts = [fields for name, fields in events if name == "llm.completed"]
    assert [a["provider"] for a in attempts] == ["bedrock", "bedrock"]
    assert [a["status"] for a in attempts] == ["success", "failure"]
    assert attempts[0]["input_tokens"] == 0 and attempts[0]["inference_duration_ms"] == 0


@pytest.mark.parametrize(
    "provider_type,name", [(MockLLMProvider, "mock"), (OllamaProvider, "ollama")]
)
def test_local_provider_success_failure_grouping(monkeypatch, tmp_path, provider_type, name):
    events = []
    monkeypatch.setattr(missions, "emit", lambda event, **fields: events.append((event, fields)))
    provider = provider_type()
    monkeypatch.setattr(
        provider, "complete", lambda _: CompletionResponse(content="ok", provider_name=name)
    )
    service = MissionService(
        provider=provider, tools=ToolRegistry([]), checkpoint_store=FileCheckpointStore(tmp_path)
    )
    service.submit("test")

    def fail(_):
        raise ProviderError("SENSITIVE")

    monkeypatch.setattr(provider, "complete", fail)
    service.submit("test")
    attempts = [fields for event, fields in events if event == "llm.completed"]
    assert [a["provider"] for a in attempts] == [name, name]
    assert [a["status"] for a in attempts] == ["success", "failure"]
