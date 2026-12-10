"""Evaluator correctness tests use observations, not application-quality assertions."""

import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

from deepinvestigator.evaluation.mission_workflow import (
    RetrievalAdapter,
    ScriptedProvider,
    citation_metrics,
    default_service,
    normalize_report,
    observe,
    run_evaluation,
    score_case,
    write_outputs,
)


def test_scoring_uses_observations_and_expectations() -> None:
    case = {"checks": [{"path": "status", "op": "equals", "value": "completed"}]}
    assert score_case(case, {"status": "completed"}, set())[0] == "passed"
    assert score_case(case, {"status": "failed"}, set())[0] == "failed"
    case["checks"][0]["value"] = "failed"
    assert score_case(case, {"status": "failed"}, set())[0] == "passed"


def test_capability_availability_and_blocking() -> None:
    availability = {"checks": [{"path": "available_tools", "op": "contains", "value": "search"}]}
    assert score_case(availability, {"available_tools": []}, set())[0] == "failed"
    dependent = {
        "requires": ["search"],
        "checks": [{"path": "executed", "op": "equals", "value": True}],
    }
    assert score_case(dependent, {"executed": False}, set())[0] == "blocked"
    assert score_case(dependent, {"executed": False}, {"search"})[0] == "failed"


def test_citation_denominators_resolution_and_coverage() -> None:
    assert citation_metrics([], [])["resolution"]["value"] is None
    assert citation_metrics([], [])["coverage"]["value"] is None
    findings = [
        {"kind": "fact", "evidence_ids": ["valid", "invalid"]},
        {"kind": "observation", "evidence_ids": []},
    ]
    metrics = citation_metrics(findings, [{"id": "valid"}])
    assert metrics["resolution"]["numerator"] == 1
    assert metrics["resolution"]["denominator"] == 2
    assert metrics["coverage"]["numerator"] == 1
    assert metrics["coverage"]["denominator"] == 2
    assert metrics["semantic_support"]["value"] is None


def test_unsupported_summary_exact_fixture() -> None:
    case = {"checks": [{"path": "summary", "op": "not_contains", "value": "999 degrees"}]}
    assert score_case(case, {"summary": "The limit is 999 degrees."}, set())[0] == "failed"
    assert score_case(case, {"summary": "Insufficient evidence."}, set())[0] == "passed"


def test_real_evidence_link_scoring_rejects_unrelated_items() -> None:
    case = {
        "checks": [
            {
                "path": "evidence",
                "op": "list_contains_field",
                "field": "id",
                "value_path": "retrieved.id",
            },
            {"path": "findings", "op": "finding_cites", "value_path": "retrieved.id"},
        ]
    }
    observation = {
        "retrieved": {"id": "real"},
        "evidence": [{"id": "wrong"}],
        "findings": [{"evidence_ids": ["wrong"]}],
    }
    assert score_case(case, observation, set())[0] == "failed"
    observation["evidence"] = [{"id": "real"}]
    assert score_case(case, observation, set())[0] == "failed"
    observation["findings"] = [{"evidence_ids": ["real"]}]
    assert score_case(case, observation, set())[0] == "passed"
    observation["retrieved"] = {}
    assert score_case(case, observation, set())[0] == "failed"


def test_reference_labels_never_enter_provider_requests() -> None:
    case = {
        "scope": "fixture_tool",
        "fixture": "passage",
        "objective": "Inspect.",
        "script": [{"content": "No conclusion."}],
        "checks": [{"path": "summary", "op": "equals", "value": "SECRET_REFERENCE_LABEL"}],
    }
    observation = observe(case)
    assert "SECRET_REFERENCE_LABEL" not in json.dumps(observation["provider_requests"])


def test_default_service_rejects_missing_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi import FastAPI

    from deepinvestigator.api import app as app_module

    monkeypatch.setattr(app_module, "create_app", FastAPI)
    with pytest.raises(RuntimeError, match="uniquely identify"):
        default_service(ScriptedProvider([{"content": "No conclusion."}]), tmp_path)


def test_real_retrieval_returns_page_metadata() -> None:
    result = RetrievalAdapter().execute({"query": "operating temperature limit"})
    passage = result.output["passages"][0]
    assert passage["page_number"] == 1
    assert passage["filename"] == "synthetic_manual.pdf"
    assert passage["evidence_id"]


def test_reproducibility_and_raw_observations() -> None:
    first = run_evaluation()
    assert normalize_report(first) == normalize_report(run_evaluation())
    assert all("provider_requests" in result["observed"] for result in first["results"])
    assert all("id" in result["observed"]["raw_mission"] for result in first["results"])


def test_baseline_projection_rejects_changed_run_and_omits_raw_requests() -> None:
    spec = importlib.util.spec_from_file_location(
        "freeze_baseline", Path("scripts/freeze_mission_workflow_baseline.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    first = run_evaluation()
    baseline = module.freeze(first, run_evaluation())
    assert "raw_mission" not in json.dumps(baseline)
    assert "provider_requests" not in json.dumps(baseline["results"][0]["observation"])
    changed = json.loads(json.dumps(first))
    changed["results"][0]["observed"]["status"] = "failed"
    with pytest.raises(ValueError, match="runs differ"):
        module.freeze(first, changed)


def test_output_refuses_external_existing_and_traversal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    payload = {"results": []}
    for path in (tmp_path / "evals" / "reports", Path("data/processed/../processed/run")):
        with pytest.raises(ValueError):
            write_outputs(path, payload)
    existing = tmp_path / "data" / "processed" / "existing"
    existing.mkdir(parents=True)
    (existing / "important.txt").write_text("preserve", encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_outputs(existing, payload)
    destination = tmp_path / "data" / "processed" / "run"
    write_outputs(destination, payload)
    original = (destination / "mission_workflow.json").read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_outputs(Path("data/processed/run"), payload)
    assert json.loads(original) == payload
    assert (destination / "mission_workflow.json").read_text(encoding="utf-8") == original


def test_output_rejects_symlink_alias(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "data" / "processed"
    root.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (root / "alias").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks unavailable")
    with pytest.raises(ValueError):
        write_outputs(root / "alias" / "run", {"results": []})


@pytest.mark.skipif(os.name != "nt", reason="Windows junction test")
def test_output_rejects_junction_alias(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "data" / "processed"
    root.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(root / "alias"), str(outside)],
        capture_output=True,
        check=False,
    )
    if result.returncode:
        pytest.skip("junction creation unavailable")
    with pytest.raises(ValueError):
        write_outputs(root / "alias" / "run", {"results": []})
