"""Offline contracts for the real campaign and investigation/diagnostic policy."""

import inspect
import json
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

from deepinvestigator.api.app import create_app
from deepinvestigator.evaluation.native_workflow import parse_candidates, pdf_fixture
from deepinvestigator.evaluation.real_llm import (
    BUDGET,
    DATASET,
    OPTIONS,
    REFERENCES,
    RecordingOllama,
    RecordingVerifier,
    fresh_output,
    observe,
    preflight,
    review,
    smoke,
    summarize,
    validate_inputs,
)
from deepinvestigator.llm.models import ChatMessage, CompletionRequest, CompletionResponse
from deepinvestigator.llm.providers import (
    BedrockProvider,
    MockLLMProvider,
    OllamaProvider,
    ProviderError,
)
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.semantic import VerificationRequest
from deepinvestigator.semantic_rules import ConservativeRuleVerifier
from deepinvestigator.services.grounding import FindingsOutput
from deepinvestigator.services.missions import SYSTEM_POLICY, FileCheckpointStore, MissionService
from deepinvestigator.tools.documents import create_mission_tools


def test_fresh_output(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError):
        fresh_output(tmp_path / "outside")
    target = fresh_output(Path("data/processed/campaign"))
    with pytest.raises(FileExistsError):
        fresh_output(target)


def test_reference_isolation():
    cases = json.loads(DATASET.read_text(encoding="utf-8"))["cases"]
    refs = json.loads(REFERENCES.read_text(encoding="utf-8"))
    assert len(cases) == len(refs) == 8
    assert {c["id"] for c in cases} == set(refs)
    assert all(set(c) == {"id", "category", "objective"} for c in cases)
    assert OPTIONS["num_gpu"] == 0 and BUDGET.max_retries == 0


@pytest.mark.parametrize("final_kind", ["empty", "nonempty", "malformed"])
def test_actual_workflow_utf8(tmp_path, monkeypatch, final_kind):
    calls = []

    def post(url, **kwargs):
        payload = kwargs["json"]
        assert payload["options"] == OPTIONS and payload["keep_alive"] == "5m"
        assert kwargs["timeout"] == 360
        calls.append(payload)
        if len(calls) == 1:
            assert "format" not in payload
            assert [t["function"]["name"] for t in payload["tools"]] == ["search_documents"]
            body = {
                "message": {
                    "tool_calls": [
                        {
                            "id": "search-1",
                            "function": {
                                "name": "search_documents",
                                "arguments": {"query": "temperature"},
                            },
                        }
                    ]
                }
            }
        else:
            assert payload["format"] == FindingsOutput.model_json_schema()
            assert "tools" not in payload
            assistant = payload["messages"][-2]
            assert assistant["tool_calls"] == [
                {
                    "type": "function",
                    "function": {"name": "search_documents", "arguments": {"query": "temperature"}},
                }
            ]
            tool = payload["messages"][-1]
            assert tool["tool_name"] == "search_documents" and "tool_call_id" not in tool
            passage = json.loads(tool["content"])["output"]["passages"][0]
            content = '{"findings": []}'
            if final_kind == "nonempty":
                content = json.dumps(
                    {
                        "findings": [
                            {
                                "statement": passage["content"],
                                "confidence": None,
                                "kind": "fact",
                                "evidence_ids": [passage["evidence_id"]],
                            }
                        ]
                    }
                )
            elif final_kind == "malformed":
                content = 'Here is JSON: ```json\n{"findings": {}}\n```'
            body = {"message": {"content": content}, "prompt_eval_count": 40, "eval_count": 15}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    reader = PdfReader(BytesIO(pdf_fixture(r"Temperature range is 70\22680 C; caf\351.")))
    reader.pages[0]["/Resources"]["/Font"]["/F1"][NameObject("/Encoding")] = NameObject(
        "/WinAnsiEncoding"
    )
    writer = PdfWriter()
    writer.add_page(reader.pages[0])
    buffer = BytesIO()
    writer.write(buffer)
    pdf = tmp_path / "manual.pdf"
    pdf.write_bytes(buffer.getvalue())
    original_read = Path.read_text

    def windows_read(path, *args, **kwargs):
        if path.parent.name == "checkpoints" and not args:
            kwargs.setdefault("encoding", "cp1252")
        return original_read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", windows_read)

    class SupportingVerifier:
        def verify(self, request):
            from deepinvestigator.semantic import VerificationResult

            return VerificationResult(
                status="completed",
                verdict="supported",
                relevant_evidence_ids=tuple(e.evidence_id for e in request.evidence),
                verifier_id="offline-fixture",
            )

    observed = observe(
        {"objective": "Find temperature limits"},
        tmp_path / "run",
        RecordingOllama(post=post),
        RetrievalService(),
        SupportingVerifier() if final_kind == "nonempty" else ConservativeRuleVerifier(),
        "fake:7b",
        [pdf],
    )
    assert len(calls) == len(observed["wire_records"]) == 2
    assert observed["mission"] == observed["checkpoint"]
    assert observed["report"] == observed["checkpoint"]["report"]
    assert "70\u201380" in observed["mission"]["evidence"][0]["content"]
    assert "caf\u00e9" in observed["mission"]["evidence"][0]["content"]
    assert observed["candidate_envelope_valid"] == (final_kind != "malformed")
    assert observed["provider_records"][-1]["response"]["input_tokens"] == 40
    if final_kind == "nonempty":
        assert len(observed["report"]["findings"]) == 1 and observed["verification"]
    elif final_kind == "malformed":
        assert observed["mission"]["errors"] and not observed["report"]["findings"]
    result = review({"objective": "Find limits"}, {}, observed)
    assert result["grounded_precision"] is None and result["unresolved_human_judgment"]
    assert result["observation_consistency"]
    assert result["empty_report_abstention_proxy"] == (final_kind == "empty")
    observed["checkpoint"] = {}
    assert not review({"objective": "Find limits"}, {}, observed)["empty_report_abstention_proxy"]


@pytest.mark.parametrize(
    ("policy", "names"),
    [
        ("investigation", ["search_documents"]),
        ("diagnostic", ["echo_objective"]),
        ("mock", ["echo_objective", "search_documents"]),
    ],
)
def test_shared_tool_policies(policy, names):
    assert [
        t.name for t in create_mission_tools(RetrievalService(), policy=policy).definitions
    ] == names


@pytest.mark.parametrize(
    ("backend", "policy", "names"),
    [
        ("ollama", None, ["search_documents"]),
        ("bedrock", None, ["search_documents"]),
        ("mock", None, ["echo_objective", "search_documents"]),
        ("ollama", "diagnostic", ["echo_objective"]),
    ],
)
def test_api_tool_exposure(tmp_path, monkeypatch, backend, policy, names):
    requests = []

    class Provider:
        def complete(self, request):
            requests.append(request)
            return CompletionResponse(content='{"findings": []}')

    monkeypatch.setenv("DEEPINVESTIGATOR_LLM_PROVIDER", backend)
    monkeypatch.setattr("deepinvestigator.api.app.create_llm_provider", lambda _: Provider())
    app = create_app(
        retrieval_service=RetrievalService(),
        tool_policy=policy,
        semantic_verifier=ConservativeRuleVerifier(),
    )
    route = next(r for r in app.routes if isinstance(r, APIRoute) and r.path == "/v1/missions")
    service = inspect.getclosurevars(route.endpoint).nonlocals["mission_service"]
    service._store = FileCheckpointStore(tmp_path)
    with TestClient(app) as client:
        assert client.post("/v1/missions", json={"objective": "Inspect manual"}).status_code == 202
    assert [t.name for t in requests[0].tools] == names


def test_injected_registry_unchanged(tmp_path):
    registry = create_mission_tools(RetrievalService(), policy="diagnostic")
    service = MissionService(
        provider=MockLLMProvider(), tools=registry, checkpoint_store=FileCheckpointStore(tmp_path)
    )
    app = create_app(service=service, tool_policy="investigation")
    with TestClient(app) as client:
        mid = client.post("/v1/missions", json={"objective": "Demo"}).json()["mission_id"]
        mission = client.get(f"/v1/missions/{mid}").json()
    assert mission["tool_results"][0]["tool_name"] == "echo_objective"


def test_failed_transport():
    def fail(*args, **kwargs):
        raise httpx.ConnectError("offline")

    provider = RecordingOllama(post=fail)
    with pytest.raises(ProviderError):
        provider.complete(CompletionRequest(model="fake", messages=[ChatMessage(role="user")]))
    assert "error" in provider.records[0] and "error" in provider.wire[0]


@pytest.mark.parametrize("content", ["not JSON", '{"findings": "invalid"}'])
def test_malformed_final(content):
    assert parse_candidates(content) == (False, [])


def test_preflight_metadata_only(monkeypatch):
    def handle(request):
        if request.url.path == "/api/version":
            data = {"version": "test"}
        elif request.url.path == "/api/tags":
            data = {"models": [{"name": "fake:7b", "digest": "abc"}]}
        else:
            assert request.url.path == "/api/show"
            data = {"capabilities": ["completion", "tools"]}
        return httpx.Response(200, json=data)

    original = httpx.Client
    monkeypatch.setattr(
        "deepinvestigator.evaluation.real_llm.httpx.Client",
        lambda **kw: original(**kw, transport=httpx.MockTransport(handle)),
    )
    monkeypatch.setattr(
        "deepinvestigator.evaluation.real_llm.available_physical_ram_bytes", lambda: 10 * 1024**3
    )
    result = preflight("fake:7b")
    assert result["compatible"] and result["identity"]["digest"] == "abc"


def test_summary_unavailable_states():
    summary = summarize([], planned=8)
    assert summary["candidate_citation_validity"]["value"] is None
    assert summary["campaign_observation_coverage"]["denominator"] == 8
    assert summary["functional_success"]["status"] == "pending_independent_human_review"
    assert summary["explicit_abstention"]["status"] == "unavailable"


def test_verification_recording():
    verifier = RecordingVerifier(ConservativeRuleVerifier())
    result = verifier.verify(VerificationRequest(claim="Unverified", evidence=()))
    assert verifier.records[0]["result"] == result.model_dump(mode="json")


def test_partial_observations(tmp_path):
    def fail(*args, **kwargs):
        raise ValueError("unexpected failure")

    provider = RecordingOllama(post=fail)
    try:
        observe(
            {"objective": "Inspect"},
            tmp_path / "run",
            provider,
            RetrievalService(),
            ConservativeRuleVerifier(),
            "fake:7b",
            [],
        )
    except Exception:
        partial = json.loads((tmp_path / "run/partial.json").read_text(encoding="utf-8"))
        assert partial["checkpoints"] and partial["wire_records"][0]["error"]
    else:
        assert list((tmp_path / "run/checkpoints").glob("*.json"))
        assert provider.records[0]["error"]


def test_smoke_fake_native_transport(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    calls = []

    def post(url, **kwargs):
        payload = kwargs["json"]
        assert payload["options"] == OPTIONS and payload["keep_alive"] == "5m"
        assert kwargs["timeout"] == 360
        assert payload["messages"][0] == {"role": "system", "content": SYSTEM_POLICY}
        calls.append(payload)
        if len(calls) == 1:
            assert "format" not in payload
            assert [t["function"]["name"] for t in payload["tools"]] == ["echo_objective"]
            body = {
                "message": {
                    "tool_calls": [
                        {
                            "function": {
                                "name": "echo_objective",
                                "arguments": {"objective": "violet lantern"},
                            }
                        }
                    ]
                }
            }
        else:
            assert (
                payload["format"] == FindingsOutput.model_json_schema() and "tools" not in payload
            )
            tool = payload["messages"][-1]
            assert tool["tool_name"] == "echo_objective"
            assert json.loads(tool["content"])["output"]["objective"] == "violet lantern"
            body = {"message": {"content": '{"findings": []}'}}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    smoke(Path("data/processed/smoke"), "fake:7b", post)
    assert len(calls) == 2


def test_alignment_rejected_before_weights(tmp_path, monkeypatch):
    from deepinvestigator.evaluation import real_llm

    dataset, refs = tmp_path / "cases.json", tmp_path / "refs.json"
    dataset.write_text('{"cases": []}', encoding="utf-8")
    refs.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(real_llm, "DATASET", dataset)
    monkeypatch.setattr(real_llm, "REFERENCES", refs)
    with pytest.raises(ValueError, match="alignment"):
        validate_inputs({"identity": {"digest": real_llm.EXPECTED_MODEL_DIGEST}})


def test_provider_rejects_unmatched_tool_result():
    with pytest.raises(ProviderError, match="Unmatched"):
        OllamaProvider._wire_messages(
            [ChatMessage(role="tool", content="result", tool_call_id="missing")]
        )


def test_other_providers_remain_prompt_only():
    request = CompletionRequest(
        model="fake",
        messages=[ChatMessage(role="user", content="Inspect")],
        response_schema=FindingsOutput.model_json_schema(),
    )
    plain = request.model_copy(update={"response_schema": None})
    assert MockLLMProvider().complete(request) == MockLLMProvider().complete(plain)
    bedrock = BedrockProvider(region_name="test", client=object())
    assert bedrock._to_converse_request(request) == bedrock._to_converse_request(plain)
    request.tools = create_mission_tools(RetrievalService()).definitions

    def never(*args, **kwargs):
        raise AssertionError("Invalid request reached transport")

    with pytest.raises(ProviderError, match="tool selection"):
        OllamaProvider(post=never).complete(request)


def test_campaign_rejects_changed_model_digest():
    with pytest.raises(ValueError, match="unchanged"):
        validate_inputs({"identity": {"digest": "a" * 64}})
