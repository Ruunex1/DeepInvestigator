"""Offline policy and report-validation tests; no model imports or inference."""

import copy
import json
from itertools import product
from pathlib import Path

import pytest

from deepinvestigator.evaluation.semantic_dataset import load_semantic_dataset
from deepinvestigator.evaluation.semantic_hybrid import (
    BACKENDS,
    POLICIES,
    decide,
    load_inputs,
    simulate,
    write_simulation,
)
from deepinvestigator.semantic import SemanticVerdict as V
from deepinvestigator.semantic import VerificationResult, VerificationStatus

DATASET = Path("evals/datasets/semantic_grounding_dev_v1.json")


def _result(
    verdict: V | None, status: VerificationStatus = VerificationStatus.COMPLETED
) -> VerificationResult:
    return VerificationResult(
        status=status,
        verdict=verdict,
        verifier_id="test",
        relevant_evidence_ids=("test",) if verdict in (V.SUPPORTED, V.CONTRADICTED) else (),
    )


@pytest.mark.parametrize("m,d,o", product(V, repeat=3))
def test_all_decision_tables(m: V, d: V, o: V) -> None:
    p = {"minilm": _result(m), "deberta": _result(d), "ollama": _result(o)}
    expected = {
        "H1": m if m == d else V.INSUFFICIENT,
        "H2": m if m != V.INSUFFICIENT else d,
        "H3": m if m != V.INSUFFICIENT and m == d else V.INSUFFICIENT,
        "H4": m if m == d == o else V.INSUFFICIENT,
        "H5": m
        if m == d and m != V.INSUFFICIENT
        else o
        if m == d == V.INSUFFICIENT
        else V.INSUFFICIENT,
        "H6": m if m in (d, o) else d if d == o else V.INSUFFICIENT,
    }
    expected_calls = {
        "H1": ("minilm", "deberta"),
        "H2": ("minilm",) if m != V.INSUFFICIENT else ("minilm", "deberta"),
        "H3": ("minilm",) if m == V.INSUFFICIENT else ("minilm", "deberta"),
        "H4": ("minilm", "deberta", "ollama"),
        "H5": ("minilm", "deberta", "ollama")
        if m == d == V.INSUFFICIENT
        else ("minilm", "deberta"),
        "H6": ("minilm", "deberta", "ollama"),
    }
    for policy in POLICIES:
        result, calls = decide(policy, p)
        assert result.verdict == expected[policy]
        assert calls == expected_calls[policy]


@pytest.mark.parametrize("status", [VerificationStatus.ERROR, VerificationStatus.UNAVAILABLE])
def test_called_failure_stops_and_uncalled_failure_is_ignored(status: VerificationStatus) -> None:
    p = {
        "minilm": _result(V.SUPPORTED),
        "deberta": _result(None, status),
        "ollama": _result(V.SUPPORTED),
    }
    result, calls = decide("H1", p)
    assert (result.status, result.verdict, calls) == (status, None, ("minilm", "deberta"))
    result, calls = decide("H2", p)
    assert (result.verdict, calls) == (V.SUPPORTED, ("minilm",))
    p["minilm"] = _result(None, status)
    result, calls = decide("H6", p)
    assert (result.status, result.verdict, calls) == (status, None, ("minilm",))


def _reports(tmp_path: Path) -> dict[str, Path]:
    dataset = load_semantic_dataset(DATASET)
    import hashlib

    digest = hashlib.sha256(DATASET.read_bytes()).hexdigest()
    paths = {}
    for name, backend in BACKENDS.items():
        report = {
            "protocol": "semantic-development-eval-v1",
            "dataset_version": dataset.version,
            "dataset_sha256": digest,
            "backend": backend,
            "case_order": "sha256-id-order-v1",
            "configuration": {
                "verifier_version": backend,
                "verifier_source_sha256": "a" * 64,
                "runner_source_sha256": "b" * 64,
            },
            "results": [
                {
                    "case": {"id": case.id, "category": case.category, "scope": "development"},
                    "expected": case.reference.verdict.value,
                    "predicted": V.INSUFFICIENT.value,
                    "verification_status": "completed",
                    "latency_ms": 1.0,
                }
                for case in dataset.cases
            ],
        }
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        paths[name] = path
    return paths


@pytest.mark.parametrize(
    "mutation", ["missing", "duplicate", "mismatch", "label", "status", "provenance"]
)
def test_reject_incompatible_reports(tmp_path: Path, mutation: str) -> None:
    paths = _reports(tmp_path)
    report = json.loads(paths["minilm"].read_text(encoding="utf-8"))
    rows = report["results"]
    if mutation == "missing":
        rows.pop()
    elif mutation == "duplicate":
        rows[1]["case"]["id"] = rows[0]["case"]["id"]
    elif mutation == "mismatch":
        rows[0]["case"]["id"] = "sg_999"
    elif mutation == "label":
        rows[0]["expected"] = (
            "contradicted" if rows[0]["expected"] != "contradicted" else "supported"
        )
    elif mutation == "status":
        rows[0]["verification_status"] = "error"
    else:
        report["configuration"]["verifier_version"] = "other"
    paths["minilm"].write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError):
        load_inputs(DATASET, paths)


def test_reference_independence_and_call_accounting(tmp_path: Path) -> None:
    paths = _reports(tmp_path)
    dataset, loaded = load_inputs(DATASET, paths)
    replay = simulate(dataset, loaded)
    assert replay["results"]["H2"]["metrics"]["backend_calls"] == {"minilm": 36, "deberta": 36}
    assert replay["results"]["H3"]["metrics"]["backend_calls"] == {"minilm": 36}
    assert replay["results"]["H5"]["metrics"]["backend_calls"] == {
        "minilm": 36,
        "deberta": 36,
        "ollama": 36,
    }
    assert replay["results"]["H5"]["metrics"]["warm_replay_total_ms"] == 108.0
    altered = copy.deepcopy(loaded)
    for item in altered.values():
        for row in item["rows"].values():
            row["expected"] = "supported"
            row["case"]["id"] = "ignored-after_alignment"
    second = simulate(dataset, altered)
    assert replay["results"]["H5"]["cases"] == second["results"]["H5"]["cases"]


def test_simulated_failure_is_not_semantic_abstention(tmp_path: Path) -> None:
    paths = _reports(tmp_path)
    report = json.loads(paths["minilm"].read_text(encoding="utf-8"))
    report["results"][0]["verification_status"] = "unavailable"
    report["results"][0]["predicted"] = None
    paths["minilm"].write_text(json.dumps(report), encoding="utf-8")
    dataset, loaded = load_inputs(DATASET, paths)
    replay = simulate(dataset, loaded)
    metrics = replay["results"]["H6"]["metrics"]
    assert metrics["operational_status_counts"] == {"error": 0, "unavailable": 1}
    assert metrics["semantic_judgment_coverage"]["numerator"] == 35
    failed = next(row for row in replay["results"]["H6"]["cases"] if row["status"] == "unavailable")
    assert failed["verdict"] is None
    assert failed["calls"] == ["minilm"]


def test_output_must_be_fresh_and_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    output = Path("data/processed/fresh")
    write_simulation(output, {"test": True})
    with pytest.raises(FileExistsError):
        write_simulation(output, {})
    with pytest.raises(ValueError):
        write_simulation(Path("outside"), {})
