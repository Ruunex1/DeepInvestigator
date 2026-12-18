"""Offline semantic gates exercised through the real mission API."""

import json
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.domain.models import Evidence, Finding
from deepinvestigator.evaluation.mission_workflow import synthetic_pdf
from deepinvestigator.llm.models import CompletionRequest, CompletionResponse, ToolCall
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.semantic import VerificationRequest, VerificationResult
from deepinvestigator.semantic_config import SemanticSettings, create_semantic_verifier
from deepinvestigator.semantic_minilm import MiniLMLoadError
from deepinvestigator.semantic_rules import ConservativeRuleVerifier
from deepinvestigator.services.missions import FileCheckpointStore, MissionService
from deepinvestigator.tools.documents import SearchDocumentsTool
from deepinvestigator.tools.registry import ToolRegistry


class ProposalProvider:
    def __init__(self, *, claim: str, invalid: bool = False) -> None:
        self.claim = claim
        self.invalid = invalid

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        if request.tools:
            return CompletionResponse(
                content="The limit is 999 degrees Celsius.",
                tool_calls=[
                    ToolCall(
                        id="search",
                        name="search_documents",
                        arguments={"query": "temperature limit"},
                    )
                ],
            )
        passages = json.loads(request.messages[-1].content)["output"]["passages"]
        evidence_id = "unknown" if self.invalid else passages[0]["evidence_id"]
        return CompletionResponse(
            content=json.dumps(
                {
                    "findings": [
                        {"statement": self.claim, "kind": "fact", "evidence_ids": [evidence_id]}
                    ]
                }
            )
        )


class CapturingVerifier:
    verifier_id = "scripted-v1"

    def __init__(self, verdict: str = "supported", *, failure: str | None = None) -> None:
        self.verdict = verdict
        self.failure = failure
        self.requests: list[VerificationRequest] = []

    def verify(self, request: VerificationRequest) -> VerificationResult:
        self.requests.append(request)
        if self.failure == "raise":
            raise RuntimeError("Private failure detail")
        if self.failure == "malformed":
            return "invalid"  # type: ignore[return-value]
        if self.failure == "wrong-id":
            return VerificationResult(
                status="completed",
                verdict="supported",
                relevant_evidence_ids=("unknown",),
                verifier_id=self.verifier_id,
            )
        if self.failure in {"error", "unavailable"}:
            return VerificationResult(status=self.failure, verifier_id=self.verifier_id)
        return VerificationResult(
            status="completed",
            verdict=self.verdict,
            relevant_evidence_ids=tuple(item.evidence_id for item in request.evidence)
            if self.verdict != "insufficient_evidence"
            else (),
            verifier_id=self.verifier_id,
        )


def _client(
    tmp_path: Path,
    verifier: CapturingVerifier | ConservativeRuleVerifier,
    *,
    claim: str = "The operating temperature limit is 80 degrees Celsius.",
    invalid: bool = False,
) -> tuple[TestClient, MissionService]:
    retrieval = RetrievalService()
    retrieval.ingest_pdf("manual.pdf", synthetic_pdf())
    retrieval.ingest_pdf("manual-copy.pdf", synthetic_pdf() + b"\n% distinct copy\n")
    service = MissionService(
        provider=ProposalProvider(claim=claim, invalid=invalid),
        tools=ToolRegistry([SearchDocumentsTool(retrieval)]),
        checkpoint_store=FileCheckpointStore(tmp_path),
        semantic_verifier=verifier,
    )
    return TestClient(create_app(service=service, retrieval_service=retrieval)), service


@pytest.mark.parametrize(
    ("verdict", "failure", "accepted", "limitation"),
    [
        ("supported", None, True, None),
        ("contradicted", None, False, "contradicted"),
        ("insufficient_evidence", None, False, "insufficient"),
        ("supported", "error", False, "failed or was unavailable"),
        ("supported", "unavailable", False, "failed or was unavailable"),
        ("supported", "raise", False, "failed or was unavailable"),
        ("supported", "malformed", False, "failed or was unavailable"),
        ("supported", "wrong-id", False, "failed or was unavailable"),
    ],
)
def test_api_semantic_gate_and_checkpoint(
    tmp_path: Path, verdict: str, failure: str | None, accepted: bool, limitation: str | None
) -> None:
    verifier = CapturingVerifier(verdict, failure=failure)
    client, service = _client(tmp_path, verifier)
    response = client.post("/v1/missions", json={"objective": "Find the limit."})
    assert response.status_code == 202
    mission_id = response.json()["mission_id"]
    mission = client.get(f"/v1/missions/{mission_id}").json()
    report = client.get(f"/v1/missions/{mission_id}/report").json()
    checkpoint = FileCheckpointStore(tmp_path).load(UUID(mission_id))
    assert mission["status"] == "completed"
    assert bool(mission["findings"]) is accepted
    assert report["findings"] == mission["findings"]
    assert checkpoint.findings == service.get(UUID(mission_id)).findings
    assert checkpoint.report is not None and checkpoint.report.summary == report["summary"]
    assert len(verifier.requests) == 1
    request = verifier.requests[0]
    assert len(request.evidence) == 1
    assert request.evidence[0].evidence_id in {item["id"] for item in mission["evidence"]}
    if accepted:
        assert request.evidence[0].evidence_id == mission["findings"][0]["evidence_ids"][0]
    assert set(request.model_dump()) == {"claim", "evidence"}
    assert len(mission["evidence"]) >= 2  # uncited passages stay outside the verifier request
    assert "999 degrees" not in report["summary"]
    if accepted:
        assert request.claim in report["summary"]
        assert request.evidence[0].evidence_id in report["summary"]
    else:
        assert report["summary"] == "Insufficient verified evidence to establish a conclusion."
        assert request.claim not in report["summary"]
    if limitation:
        assert any(limitation in item for item in report["limitations"])
    assert "Private failure detail" not in json.dumps(report)


def test_invalid_citation_never_calls_verifier(tmp_path: Path) -> None:
    verifier = CapturingVerifier()
    client, _service = _client(tmp_path, verifier, invalid=True)
    mission_id = client.post("/v1/missions", json={"objective": "Find the limit."}).json()[
        "mission_id"
    ]
    assert not verifier.requests
    assert not client.get(f"/v1/missions/{mission_id}/report").json()["findings"]


def test_rules_default_and_real_rules_accept_exact_pdf_sentence(tmp_path: Path) -> None:
    assert isinstance(create_semantic_verifier(SemanticSettings()), ConservativeRuleVerifier)
    client, _service = _client(tmp_path, ConservativeRuleVerifier())
    mission_id = client.post("/v1/missions", json={"objective": "Find the limit."}).json()[
        "mission_id"
    ]
    assert len(client.get(f"/v1/missions/{mission_id}/report").json()["findings"]) == 1


def test_experimental_selection_loads_once_without_inference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deepinvestigator import semantic_minilm

    calls = []

    def fake_load(snapshot: Path, *, threads: int):
        calls.append((snapshot, threads))
        return CapturingVerifier(), {}

    monkeypatch.setattr(semantic_minilm, "load_minilm", fake_load)
    verifier = create_semantic_verifier(
        SemanticSettings(backend="guarded-minilm-v2", snapshot=Path("pinned"), threads=2)
    )
    assert verifier.verifier_id == "guarded-minilm-nli-fp32-v2"
    assert calls == [(Path("pinned"), 2)]


def test_experimental_load_failure_has_no_rules_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deepinvestigator import semantic_minilm

    def failed_load(snapshot: Path, *, threads: int):
        raise MiniLMLoadError("unavailable", "Snapshot absent")

    monkeypatch.setattr(semantic_minilm, "load_minilm", failed_load)
    verifier = create_semantic_verifier(SemanticSettings(backend="guarded-minilm-v2"))
    result = verifier.verify(VerificationRequest(claim="Claim", evidence=()))
    assert result.status == "unavailable"
    assert result.verdict is None
    assert result.verifier_id == "guarded-minilm-nli-fp32-v2"
    assert result.diagnostic == "semantic_init_unavailable"


def test_semantic_init_interop_conflict_has_sanitized_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deepinvestigator import semantic_minilm

    def failed_load(snapshot: Path, *, threads: int):
        raise MiniLMLoadError("error", "Could not load local model") from RuntimeError(
            "torch_interop_configuration_conflict"
        )

    monkeypatch.setattr(semantic_minilm, "load_minilm", failed_load)
    verifier = create_semantic_verifier(SemanticSettings(backend="guarded-minilm-v2"))
    result = verifier.verify(VerificationRequest(claim="Claim", evidence=()))
    assert result.status == "error"
    assert result.diagnostic == "semantic_init_torch_interop_conflict"


def test_semantic_event_has_counts_and_no_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deepinvestigator.services import missions

    events: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(missions, "emit", lambda name, **fields: events.append((name, fields)))
    client, _service = _client(tmp_path, CapturingVerifier("contradicted"))
    client.post("/v1/missions", json={"objective": "Find the limit."})
    fields = next(fields for name, fields in events if name == "semantic.verification.completed")
    assert fields["verifier_id"] == "scripted-v1"
    assert (fields["accepted_count"], fields["rejected_count"], fields["abstained_count"]) == (
        0,
        1,
        0,
    )
    assert isinstance(fields["duration_ms"], float)
    assert "temperature limit" not in json.dumps(fields)


def test_interrupted_checkpoint_candidates_are_reverified(tmp_path: Path) -> None:
    class EmptyProvider:
        def complete(self, request: CompletionRequest) -> CompletionResponse:
            return CompletionResponse(content='{"findings": []}')

    store = FileCheckpointStore(tmp_path)
    first = MissionService(
        provider=EmptyProvider(),
        tools=ToolRegistry([]),
        checkpoint_store=store,
        semantic_verifier=ConservativeRuleVerifier(),
    )
    mission = first.create("Resume the investigation.")
    mission.evidence = [Evidence(id="known", source="manual", content="The pump is running.")]
    mission.findings = [
        Finding(statement="The pump is running.", kind="fact", evidence_ids=["known"]),
        Finding(statement="Unsupported claim.", kind="fact", evidence_ids=["known"]),
    ]
    first.interrupt(mission.id)
    restored = MissionService(
        provider=EmptyProvider(),
        tools=ToolRegistry([]),
        checkpoint_store=store,
        semantic_verifier=ConservativeRuleVerifier(),
    )
    resumed = restored.resume(mission.id)
    assert [finding.statement for finding in resumed.findings] == ["The pump is running."]
    assert resumed.report is not None and resumed.report.findings == resumed.findings
    assert store.load(mission.id).findings == resumed.findings
