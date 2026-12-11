"""Hand-calculated metric denominators, not model performance measurements."""

import pytest

from deepinvestigator.evaluation.semantic_metrics import SemanticObservation, semantic_metrics
from deepinvestigator.semantic import SemanticVerdict as V
from deepinvestigator.semantic import VerificationResult


def test_counts_exclude_failures_and_report_abstention() -> None:
    def prediction(gold: V, pred: V, ms: float) -> SemanticObservation:
        ids = () if pred is V.INSUFFICIENT else ("e1",)
        return SemanticObservation(
            gold,
            VerificationResult(
                status="completed", verdict=pred, relevant_evidence_ids=ids, verifier_id="fixture"
            ),
            ms,
        )

    rows = [
        prediction(V.SUPPORTED, V.SUPPORTED, 1),
        prediction(V.SUPPORTED, V.INSUFFICIENT, 2),
        prediction(V.CONTRADICTED, V.SUPPORTED, 3),
        prediction(V.CONTRADICTED, V.CONTRADICTED, 4),
        prediction(V.INSUFFICIENT, V.INSUFFICIENT, 5),
        SemanticObservation(
            V.SUPPORTED, VerificationResult(status="error", verifier_id="fixture"), 6
        ),
    ]
    m = semantic_metrics(rows)
    assert m["confusion_matrix"]["contradicted"]["supported"] == 1
    assert m["per_class"]["supported"]["precision"]["value"] == 0.5
    assert m["per_class"]["contradicted"]["recall"]["value"] == 0.5
    assert m["macro_f1"]["value"] == pytest.approx(11 / 18)
    assert m["unsupported_false_acceptance"] == {"numerator": 1, "denominator": 3, "value": 1 / 3}
    assert m["supported_false_rejection"] == {"numerator": 1, "denominator": 2, "value": 0.5}
    assert m["abstention_precision"]["value"] == 0.5
    assert m["abstention_recall"]["value"] == 1
    assert m["operational_failure_rate"]["value"] == 1 / 6
    assert m["error_rate"]["value"] == 1 / 6
    assert m["unavailable_rate"]["value"] == 0
    assert m["semantic_cases"] == 5
    assert m["latency_ms"] == {"p50": 3, "p95": 6, "observed": 6, "attempts": 6}


def test_zero_denominators_are_unavailable() -> None:
    metrics = semantic_metrics([])
    assert metrics["macro_f1"]["value"] is None
    assert metrics["unsupported_false_acceptance"]["value"] is None
    assert metrics["operational_failure_rate"]["value"] is None
    assert metrics["latency_ms"]["p95"] is None


def test_unavailable_and_error_do_not_become_semantic_abstentions() -> None:
    rows = [
        SemanticObservation(
            V.SUPPORTED, VerificationResult(status="unavailable", verifier_id="fixture")
        ),
        SemanticObservation(
            V.CONTRADICTED, VerificationResult(status="error", verifier_id="fixture")
        ),
    ]
    metrics = semantic_metrics(rows)
    assert metrics["semantic_cases"] == 0
    assert metrics["abstention_precision"]["value"] is None
    assert metrics["unavailable_rate"]["value"] == 0.5
    assert metrics["error_rate"]["value"] == 0.5
    assert metrics["operational_failure_rate"]["value"] == 1


def test_conditional_perfection_does_not_hide_half_operational_failure() -> None:
    completed = VerificationResult(
        status="completed",
        verdict="supported",
        relevant_evidence_ids=("e1",),
        verifier_id="fixture",
    )
    rows = [
        SemanticObservation(V.SUPPORTED, completed),
        SemanticObservation(
            V.SUPPORTED, VerificationResult(status="unavailable", verifier_id="fixture")
        ),
    ]
    m = semantic_metrics(rows)
    assert m["per_class"]["supported"]["recall"] == {"numerator": 1, "denominator": 1, "value": 1.0}
    for metric in (
        "semantic_judgment_coverage",
        "end_to_end_correct_verdict_rate",
        "supported_claim_acceptance_recall",
    ):
        assert m[metric] == {"numerator": 1, "denominator": 2, "value": 0.5}
    assert m["operational_failure_rate"]["value"] == 0.5


def test_unsafe_acceptance_denominators_include_operational_failures_only_end_to_end() -> None:
    prediction = VerificationResult(
        status="completed",
        verdict="supported",
        relevant_evidence_ids=("e1",),
        verifier_id="fixture",
    )
    rows = [
        SemanticObservation(V.CONTRADICTED, prediction),
        SemanticObservation(
            V.INSUFFICIENT, VerificationResult(status="error", verifier_id="fixture")
        ),
    ]
    m = semantic_metrics(rows)
    assert m["unsupported_false_acceptance"] == {"numerator": 1, "denominator": 1, "value": 1.0}
    assert m["end_to_end_unsafe_acceptance"] == {"numerator": 1, "denominator": 2, "value": 0.5}
    assert m["semantic_judgment_coverage"]["value"] == 0.5


def test_macro_f1_absent_reference_or_predictions() -> None:
    supported = VerificationResult(
        status="completed",
        verdict="supported",
        relevant_evidence_ids=("e1",),
        verifier_id="fixture",
    )
    metrics = semantic_metrics([SemanticObservation(V.CONTRADICTED, supported)])
    assert metrics["per_class"]["contradicted"]["precision"]["value"] is None
    assert metrics["per_class"]["supported"]["recall"]["value"] is None
    assert metrics["per_class"]["supported"]["f1"]["value"] == 0
    assert metrics["per_class"]["contradicted"]["f1"]["value"] == 0
    assert metrics["per_class"]["insufficient_evidence"]["f1"]["value"] is None
    assert metrics["macro_f1"]["value"] is None
