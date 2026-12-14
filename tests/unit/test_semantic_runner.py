"""Runner input isolation, failure handling and output safety."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from deepinvestigator.evaluation.semantic_dataset import SemanticReference, load_semantic_dataset
from deepinvestigator.evaluation.semantic_runner import evaluate, run_development, write_report
from deepinvestigator.semantic import VerificationRequest, VerificationResult, VerificationStatus
from deepinvestigator.semantic_rules import ConservativeRuleVerifier


def test_runner_sends_only_requests_on_success() -> None:
    class RecordingVerifier:
        def __init__(self) -> None:
            self.requests: list[VerificationRequest] = []

        def verify(self, request: VerificationRequest) -> VerificationResult:
            self.requests.append(request.model_copy(deep=True))
            return VerificationResult(
                status="completed", verdict="insufficient_evidence", verifier_id="recording"
            )

    dataset = load_semantic_dataset(Path("evals/datasets/semantic_grounding_dev_v1.json"))
    verifier = RecordingVerifier()
    report = evaluate(dataset, verifier, backend_id="recording", dataset_sha256="test")
    assert len(verifier.requests) == len(dataset.cases) == 36
    observed = [request.model_dump(mode="json") for request in verifier.requests]
    expected = [case.verifier_input().model_dump(mode="json") for case in dataset.cases]
    assert sorted(json.dumps(item, sort_keys=True) for item in observed) == sorted(
        json.dumps(item, sort_keys=True) for item in expected
    )
    assert all(set(item) == {"claim", "evidence"} for item in observed)
    assert all(
        set(excerpt) == {"evidence_id", "content"}
        for item in observed
        for excerpt in item["evidence"]
    )
    assert all(
        case.reference.rationale not in json.dumps(observed) and case.id not in json.dumps(observed)
        for case in dataset.cases
    )
    assert report["metrics"]["semantic_judgment_coverage"]["numerator"] == 36
    assert report["case_order"] == "sha256-id-order-v1"
    assert len({row["expected"] for row in report["results"][:12]}) > 1


def test_runner_rejects_bad_verifier_output() -> None:
    class BadVerifier:
        def verify(self, request: VerificationRequest) -> Any:
            return {
                "status": "completed",
                "verdict": "supported",
                "relevant_evidence_ids": ["not-in-input"],
                "verifier_id": "bad",
            }

    dataset = load_semantic_dataset(Path("evals/datasets/semantic_grounding_dev_v1.json"))
    report = evaluate(dataset, BadVerifier(), backend_id="bad", dataset_sha256="test")
    assert report["metrics"]["error_rate"]["numerator"] == len(dataset.cases)
    assert report["metrics"]["semantic_judgment_coverage"]["numerator"] == 0


def test_runner_rejects_verifier_identity_mismatch() -> None:
    class WrongIdentity:
        def verify(self, request: VerificationRequest) -> VerificationResult:
            return VerificationResult(
                status="completed", verdict="insufficient_evidence", verifier_id="other"
            )

    dataset = load_semantic_dataset(Path("evals/datasets/semantic_grounding_dev_v1.json"))
    report = evaluate(dataset, WrongIdentity(), backend_id="expected", dataset_sha256="test")
    assert report["metrics"]["error_rate"]["numerator"] == 36


def test_runner_revalidates_constructed_result_objects() -> None:
    class InvalidVerifier:
        def verify(self, request: VerificationRequest) -> VerificationResult:
            return VerificationResult.model_construct(
                status=VerificationStatus.COMPLETED,
                verdict=None,
                relevant_evidence_ids=(),
                verifier_id="invalid",
            )

    dataset = load_semantic_dataset(Path("evals/datasets/semantic_grounding_dev_v1.json"))
    report = evaluate(dataset, InvalidVerifier(), backend_id="invalid", dataset_sha256="test")
    assert report["metrics"]["error_rate"]["numerator"] == len(dataset.cases)


def test_timeout_is_operational_unavailability() -> None:
    class TimeoutVerifier:
        def verify(self, request: VerificationRequest) -> VerificationResult:
            raise TimeoutError("sensitive detail")

    dataset = load_semantic_dataset(Path("evals/datasets/semantic_grounding_dev_v1.json"))
    report = evaluate(dataset, TimeoutVerifier(), backend_id="timeout", dataset_sha256="test")
    assert report["metrics"]["unavailable_rate"]["numerator"] == len(dataset.cases)
    assert report["metrics"]["semantic_judgment_coverage"]["numerator"] == 0
    assert "sensitive detail" not in json.dumps(report)


def test_output_refuses_unsafe_or_existing_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report: dict[str, Any] = {"results": [], "metrics": {}}
    with pytest.raises(ValueError):
        write_report(tmp_path / "evals" / "reports", report)
    destination = tmp_path / "data" / "processed" / "run"
    write_report(destination, report)
    before = (destination / "mission_workflow.json").read_bytes()
    with pytest.raises(FileExistsError):
        write_report(destination, report)
    assert (destination / "mission_workflow.json").read_bytes() == before


def test_heldout_data_cannot_be_run(tmp_path: Path) -> None:
    candidate = tmp_path / "heldout.json"
    candidate.write_text('{"version":"candidate-heldout-v1","cases":[]}', encoding="utf-8")
    with pytest.raises(ValueError):
        run_development(candidate, ConservativeRuleVerifier(), backend_id="conservative-rules-v1")


def test_actual_candidate_is_rejected_before_any_verifier_call() -> None:
    class NoCalls:
        calls = 0

        def verify(self, request: VerificationRequest) -> VerificationResult:
            self.calls += 1
            raise AssertionError("Candidate must not be evaluated")

    verifier = NoCalls()
    candidate = Path("evals/datasets/semantic_grounding_heldout_candidate_v1.json")
    with pytest.raises(ValueError):
        run_development(candidate, verifier, backend_id="no-calls")
    assert verifier.calls == 0


def test_development_order_and_predictions_are_reproducible() -> None:
    path = Path("evals/datasets/semantic_grounding_dev_v1.json")
    first = run_development(path, ConservativeRuleVerifier(), backend_id="conservative-rules-v1")
    second = run_development(path, ConservativeRuleVerifier(), backend_id="conservative-rules-v1")
    assert [(r["case"]["id"], r["predicted"]) for r in first["results"]] == [
        (r["case"]["id"], r["predicted"]) for r in second["results"]
    ]
    assert first["dataset_sha256"] == second["dataset_sha256"]


def test_candidate_dataset_shape_without_verification() -> None:
    raw = json.loads(
        Path("evals/datasets/semantic_grounding_heldout_candidate_v1.json").read_text(
            encoding="utf-8"
        )
    )
    assert raw["version"] == "semantic-grounding-heldout-candidate-v1"
    assert raw["status"] == "provisional_not_evaluated"
    assert len(raw["cases"]) == 30
    assert len({case["id"] for case in raw["cases"]}) == 30
    assert Counter(case["reference"]["verdict"] for case in raw["cases"]) == {
        "supported": 10,
        "contradicted": 10,
        "insufficient_evidence": 10,
    }
    for case in raw["cases"]:
        assert case["split"] == "candidate_heldout"
        request = VerificationRequest.model_validate(case["request"])
        reference = SemanticReference.model_validate(case["reference"])
        assert request.evidence or reference.verdict.value == "insufficient_evidence"
