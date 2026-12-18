"""Offline R7 dataset and runner safeguards; no private artifacts or model loading."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from deepinvestigator.llm.models import ChatMessage, CompletionRequest, MessageRole, ToolCall
from deepinvestigator.llm.providers import OllamaProvider
from deepinvestigator.semantic_config import SemanticSettings
from deepinvestigator.services.evidence import execute_native_evidence
from deepinvestigator.services.grounding import FindingsOutput
from deepinvestigator.tools.structured_analytics import CalculateStatisticsTool

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import run_real_multimodal_r7 as runner  # noqa: E402
from run_real_multimodal_r7 import (  # noqa: E402
    DATASET,
    REFERENCES,
    atomic_write,
    effective_semantic_metadata,
    load_cases,
    ratio,
    run,
    select_cases,
    snapshot_trace,
    summarize,
)


def test_split_isolation_and_reference_separation() -> None:
    development, final = load_cases("development"), load_cases("final")
    assert len(development) == len(final) == 6
    assert {case["id"] for case in development}.isdisjoint(case["id"] for case in final)
    references = json.loads(REFERENCES.read_text(encoding="utf-8"))["references"]
    assert set(references) == {case["id"] for case in development + final}
    provider_data = DATASET.read_text(encoding="utf-8")
    assert "expected_claims" not in provider_data
    assert 'number"' not in provider_data
    assert "anomaly_score" not in provider_data
    assert [case["id"] for case in select_cases("development", "dev_doc_a")] == ["dev_doc_a"]
    with pytest.raises(ValueError, match="development-only"):
        select_cases("final", "final_doc_c")
    with pytest.raises(ValueError, match="Unknown development"):
        select_cases("development", "final_doc_c")


def test_sequential_trace_snapshots_do_not_alias_nested_values(tmp_path: Path) -> None:
    recorder = SimpleNamespace(requests=[], responses=[])
    rows = []
    for case_id in ("dev_doc_a", "dev_doc_b"):
        recorder.requests.clear()
        recorder.responses.clear()
        recorder.requests.append({"case": case_id, "nested": {"ids": [case_id]}})
        recorder.responses.append({"content": case_id, "nested": {"usage": [1]}})
        rows.append({"id": case_id, **snapshot_trace(recorder)})
        atomic_write(tmp_path / "completed.json", {"cases": rows})
        recorder.requests[0]["nested"]["ids"].append("later mutation")
        recorder.responses[0]["nested"]["usage"].append(99)
    saved = json.loads((tmp_path / "completed.json").read_text(encoding="utf-8"))["cases"]
    assert saved[0]["requests"][0]["nested"]["ids"] == ["dev_doc_a"]
    assert saved[0]["responses"][0]["nested"]["usage"] == [1]
    assert saved[1]["requests"][0]["nested"]["ids"] == ["dev_doc_b"]


def test_overwrite_protection_before_model_loading(tmp_path: Path) -> None:
    output = tmp_path / "existing"
    output.mkdir()
    with pytest.raises(FileExistsError):
        run("development", output, "asset_001", resume=False)


def test_incremental_state_and_interrupted_mission_guard(tmp_path: Path) -> None:
    output = tmp_path / "existing"
    output.mkdir()
    atomic_write(
        output / "completed.json",
        {"dataset_version": "real-multimodal-r7-v1", "split": "development", "cases": []},
    )
    assert json.loads((output / "completed.json").read_text(encoding="utf-8"))["cases"] == []
    assert not (output / "completed.tmp").exists()
    atomic_write(output / "active.json", {"id": "dev_doc_a"})
    with pytest.raises(RuntimeError, match="Interrupted mission"):
        run("development", output, "asset_001", resume=True)


def test_metric_denominators_and_null() -> None:
    assert ratio(0, 0) == {"numerator": 0, "denominator": 0, "rate": None}
    metrics = summarize([])
    assert metrics["technical_completion"]["rate"] is None
    assert metrics["candidate_citation_validity"]["rate"] is None


def test_effective_semantic_metadata_omits_absolute_snapshot_path() -> None:
    metadata = effective_semantic_metadata(
        SemanticSettings(
            backend="guarded-minilm-v2",
            snapshot=Path("C:/private/models/pinned-revision"),
            threads=4,
        ),
        "guarded-minilm-nli-fp32-v2",
    )
    assert metadata["snapshot_revision"] == "pinned-revision"
    assert "private" not in json.dumps(metadata)


def test_unavailable_semantic_backend_stops_before_ingestion_or_mission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    required = {
        "DEEPINVESTIGATOR_LLM_PROVIDER": "ollama",
        "DEEPINVESTIGATOR_LLM_MODEL_ID": "qwen2.5:7b",
        "DEEPINVESTIGATOR_RETRIEVAL_MODE": "hybrid",
        "DEEPINVESTIGATOR_EMBEDDING_BACKEND": "minilm-l6-v2",
        "DEEPINVESTIGATOR_RERANKER": "none",
        "DEEPINVESTIGATOR_SEMANTIC_BACKEND": "guarded-minilm-v2",
        "DEEPINVESTIGATOR_MISSION_VISION_MANIFEST": "private.json",
    }
    for key, value in required.items():
        monkeypatch.setenv(key, value)
    settings = runner.MissionSettings(
        iterative=True,
        analytics_directory=tmp_path,
        vision_enabled=True,
        vision_config=tmp_path / "config.json",
        vision_weights=tmp_path / "weights.pth",
        vision_bank=tmp_path / "bank.npz",
        vision_fit_sha256="a" * 64,
        vision_category="bottle",
        vision_root=tmp_path,
        vision_manifest=tmp_path / "private.json",
    )
    monkeypatch.setattr(runner.MissionSettings, "from_environment", lambda: settings)
    monkeypatch.setattr(runner, "available_physical_ram_bytes", lambda: 10 * 1024**3)
    monkeypatch.setattr(
        runner,
        "create_app",
        lambda **_kwargs: SimpleNamespace(
            state=SimpleNamespace(mission_service=SimpleNamespace(_semantic_verifier=object()))
        ),
    )
    with pytest.raises(RuntimeError, match="failed to initialize"):
        runner.run(
            "development",
            tmp_path / "new-output",
            "asset_001",
            False,
            case_id="dev_doc_a",
        )
    assert not (tmp_path / "new-output" / "completed.json").exists()


def test_typed_schema_is_sent_only_on_no_tool_ollama_request() -> None:
    sent = []

    def post(_url: str, **kwargs: object) -> SimpleNamespace:
        sent.append(kwargs["json"])
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"message": {"content": '{"findings": []}'}, "done_reason": "stop"},
        )

    provider = OllamaProvider(post=post)
    provider.complete(
        CompletionRequest(
            model="qwen2.5:7b",
            messages=[
                ChatMessage(role="user", content="Inspect"),
                ChatMessage(
                    role=MessageRole.ASSISTANT,
                    tool_calls=[
                        ToolCall(id="call-1", name="search_documents", arguments={"query": "A"})
                    ],
                ),
                ChatMessage(
                    role=MessageRole.TOOL,
                    tool_call_id="call-1",
                    content='{"evidence_ids":["exact-id"]}',
                ),
            ],
            response_schema=FindingsOutput.model_json_schema(),
        )
    )
    assert sent[0]["format"] == FindingsOutput.model_json_schema()
    assert "tools" not in sent[0]
    assert sent[0]["messages"][2]["tool_name"] == "search_documents"
    assert "exact-id" in sent[0]["messages"][2]["content"]


def test_invalid_count_unit_feedback_is_bounded_and_actionable() -> None:
    tool = CalculateStatisticsTool(object())
    result = execute_native_evidence(
        tool, {"metric": "count", "unit": "degC", "filters": {"machine_id": "M-A-01"}}, []
    )
    assert result is not None and result.status == "failure"
    assert result.error == (
        "Invalid statistics arguments: omit unit and threshold for count "
        "and other non-violation metrics"
    )
