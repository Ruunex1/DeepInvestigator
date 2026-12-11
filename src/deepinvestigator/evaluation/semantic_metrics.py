"""Count-based semantic metrics; operational failures are not semantic labels."""

from collections import Counter
from dataclasses import dataclass
from math import ceil, isfinite
from typing import Any

from deepinvestigator.semantic import SemanticVerdict, VerificationResult, VerificationStatus


@dataclass(frozen=True)
class SemanticObservation:
    reference: SemanticVerdict
    result: VerificationResult
    latency_ms: float | None = None

    def __post_init__(self) -> None:
        if self.latency_ms is not None and (not isfinite(self.latency_ms) or self.latency_ms < 0):
            raise ValueError("latency must be finite and nonnegative")


def _ratio(numerator: int, denominator: int) -> dict[str, int | float | None]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
    }


def semantic_metrics(observations: list[SemanticObservation]) -> dict[str, Any]:
    """Report semantic metrics on completed cases and failure rate over all attempts."""
    counts: Counter[tuple[SemanticVerdict, SemanticVerdict]] = Counter()
    reference_totals: Counter[SemanticVerdict] = Counter()
    failures: Counter[str] = Counter()
    latencies = []
    for row in observations:
        reference_totals[row.reference] += 1
        if row.latency_ms is not None:
            latencies.append(row.latency_ms)
        if row.result.status is VerificationStatus.COMPLETED:
            assert row.result.verdict is not None
            counts[(row.reference, row.result.verdict)] += 1
        else:
            failures[row.result.status.value] += 1
    classes = list(SemanticVerdict)
    confusion = {
        gold.value: {pred.value: counts[(gold, pred)] for pred in classes} for gold in classes
    }
    per_class: dict[str, Any] = {}
    for label in classes:
        tp = counts[(label, label)]
        fp = sum(counts[(other, label)] for other in classes if other != label)
        fn = sum(counts[(label, other)] for other in classes if other != label)
        per_class[label.value] = {
            "precision": _ratio(tp, tp + fp),
            "recall": _ratio(tp, tp + fn),
            "f1": _ratio(2 * tp, 2 * tp + fp + fn),
        }
    f1s = [per_class[label.value]["f1"]["value"] for label in classes]
    macro = sum(f1s) / len(classes) if all(value is not None for value in f1s) else None
    supported = SemanticVerdict.SUPPORTED
    insufficient = SemanticVerdict.INSUFFICIENT
    unsupported_labels = [SemanticVerdict.CONTRADICTED, insufficient]
    unsupported_total = sum(counts[(gold, pred)] for gold in unsupported_labels for pred in classes)
    supported_total = sum(counts[(supported, pred)] for pred in classes)
    unsupported_all = sum(reference_totals[label] for label in unsupported_labels)
    false_accepts = sum(counts[(gold, supported)] for gold in unsupported_labels)
    completed = sum(counts.values())
    correct = sum(counts[(label, label)] for label in classes)
    latencies.sort()

    def percentile(q: float) -> float | None:
        return latencies[ceil(q * len(latencies)) - 1] if latencies else None

    return {
        "confusion_matrix": confusion,
        "per_class": per_class,
        "macro_f1": {
            "value": macro,
            "numerator": sum(f1s) if macro is not None else None,
            "denominator": len(classes),
            "classes_defined": sum(value is not None for value in f1s),
            "classes_total": len(classes),
        },
        "unsupported_false_acceptance": _ratio(false_accepts, unsupported_total),
        "end_to_end_unsafe_acceptance": _ratio(false_accepts, unsupported_all),
        "semantic_judgment_coverage": _ratio(completed, len(observations)),
        "end_to_end_correct_verdict_rate": _ratio(correct, len(observations)),
        "supported_claim_acceptance_recall": _ratio(
            counts[(supported, supported)], reference_totals[supported]
        ),
        "supported_false_rejection": _ratio(
            sum(counts[(supported, pred)] for pred in classes if pred != supported), supported_total
        ),
        "contradiction_recall": per_class[SemanticVerdict.CONTRADICTED.value]["recall"],
        "abstention_precision": per_class[insufficient.value]["precision"],
        "abstention_recall": per_class[insufficient.value]["recall"],
        "operational_failure_rate": _ratio(sum(failures.values()), len(observations)),
        "error_rate": _ratio(failures["error"], len(observations)),
        "unavailable_rate": _ratio(failures["unavailable"], len(observations)),
        "operational_status_counts": {
            "error": failures["error"],
            "unavailable": failures["unavailable"],
        },
        "semantic_cases": completed,
        "latency_ms": {
            "p50": percentile(0.5),
            "p95": percentile(0.95),
            "observed": len(latencies),
            "attempts": len(observations),
        },
    }
