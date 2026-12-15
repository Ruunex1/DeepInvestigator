"""Offline replay of fixed semantic policies; never imports or calls model backends."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from deepinvestigator.evaluation.semantic_dataset import SemanticDataset
from deepinvestigator.evaluation.semantic_metrics import SemanticObservation, semantic_metrics
from deepinvestigator.semantic import SemanticVerdict, VerificationResult, VerificationStatus

POLICY_VERSION = "semantic-hybrid-replay-v1"
BACKENDS = {
    "rules": "conservative-rules-v1",
    "minilm": "minilm-nli-fp32-v1",
    "deberta": "deberta-nli-fp32-v1",
    "ollama": "ollama-semantic-v1",
}
POLICIES = ("H1", "H2", "H3", "H4", "H5", "H6")
INSUFFICIENT = SemanticVerdict.INSUFFICIENT


def load_inputs(
    dataset_path: Path, reports: dict[str, Path]
) -> tuple[SemanticDataset, dict[str, Any]]:
    """Reject non-development, misaligned, malformed or unprovenanced saved reports."""
    if set(reports) != set(BACKENDS):
        raise ValueError("exactly rules, minilm, deberta and ollama reports are required")
    raw_dataset = dataset_path.read_bytes()
    dataset = SemanticDataset.model_validate_json(raw_dataset)
    dataset_hash = hashlib.sha256(raw_dataset).hexdigest()
    references = {case.id: case.reference.verdict.value for case in dataset.cases}
    categories = {case.id: case.category for case in dataset.cases}
    loaded: dict[str, Any] = {}
    for name, path in reports.items():
        raw = path.read_bytes()
        report = json.loads(raw)
        if (
            report.get("protocol") != "semantic-development-eval-v1"
            or report.get("dataset_version") != dataset.version
            or report.get("dataset_sha256") != dataset_hash
            or report.get("backend") != BACKENDS[name]
            or report.get("case_order") != "sha256-id-order-v1"
        ):
            raise ValueError(f"{name}: incompatible report identity")
        config = report.get("configuration")
        if (
            not isinstance(config, dict)
            or any(
                not isinstance(config.get(key), str) or not config[key]
                for key in ("verifier_version", "verifier_source_sha256", "runner_source_sha256")
            )
            or config["verifier_version"] != BACKENDS[name]
        ):
            raise ValueError(f"{name}: missing or mismatched provenance")
        rows = report.get("results")
        if not isinstance(rows, list) or len(rows) != len(references):
            raise ValueError(f"{name}: missing cases")
        by_id: dict[str, Any] = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("case"), dict):
                raise ValueError(f"{name}: invalid case row")
            case_id = row["case"].get("id")
            if not isinstance(case_id, str) or case_id in by_id:
                raise ValueError(f"{name}: duplicate or invalid case ID")
            if (
                row.get("expected") != references.get(case_id)
                or row["case"].get("scope") != "development"
                or row["case"].get("category") != categories.get(case_id)
            ):
                raise ValueError(f"{name}: case alignment or reference mismatch")
            raw_status = row.get("verification_status")
            if not isinstance(raw_status, str):
                raise ValueError(f"{name}: invalid operational status")
            status = VerificationStatus(raw_status)
            predicted = row.get("predicted")
            if (status is VerificationStatus.COMPLETED) != (predicted is not None):
                raise ValueError(f"{name}: operational status/verdict mismatch")
            if predicted is not None:
                SemanticVerdict(predicted)
            latency = row.get("latency_ms")
            if not isinstance(latency, (int, float)) or not 0 <= latency < float("inf"):
                raise ValueError(f"{name}: invalid latency")
            by_id[case_id] = row
        if set(by_id) != set(references):
            raise ValueError(f"{name}: case IDs differ from dataset")
        loaded[name] = {"sha256": hashlib.sha256(raw).hexdigest(), "report": report, "rows": by_id}
    return dataset, loaded


def decide(
    policy: str, predictions: dict[str, VerificationResult]
) -> tuple[VerificationResult, tuple[str, ...]]:
    """Apply one predeclared policy; predictions are queried only when called."""
    if policy not in POLICIES:
        raise ValueError(f"unknown policy: {policy}")
    calls: list[str] = []

    def call(name: str) -> SemanticVerdict:
        calls.append(name)
        result = predictions[name]
        if result.status is not VerificationStatus.COMPLETED:
            raise _BackendFailure(result.status)
        assert result.verdict is not None
        return result.verdict

    try:
        m = call("minilm")
        if policy == "H2" and m is not INSUFFICIENT:
            verdict = m
        elif policy == "H3" and m is INSUFFICIENT:
            verdict = INSUFFICIENT
        else:
            d = call("deberta")
            if policy == "H1":
                verdict = m if m == d else INSUFFICIENT
            elif policy == "H2":
                verdict = d
            elif policy == "H3":
                verdict = m if m == d and m is not INSUFFICIENT else INSUFFICIENT
            elif policy == "H5" and m == d and m is not INSUFFICIENT:
                verdict = m
            elif policy == "H5" and m is INSUFFICIENT and d is INSUFFICIENT:
                verdict = call("ollama")
            elif policy == "H5":
                verdict = INSUFFICIENT
            else:
                o = call("ollama")
                if policy == "H4":
                    verdict = m if m == d == o else INSUFFICIENT
                else:
                    votes = Counter((m, d, o))
                    verdict = next((v for v, count in votes.items() if count >= 2), INSUFFICIENT)
    except _BackendFailure as failure:
        return VerificationResult(status=failure.status, verifier_id=policy), tuple(calls)
    # Offline decisions do not assert evidence attribution; metrics need a valid
    # definitive result, so use a synthetic internal ID, never surfaced as evidence.
    return VerificationResult(
        status=VerificationStatus.COMPLETED,
        verdict=verdict,
        verifier_id=policy,
        relevant_evidence_ids=("offline-decision",) if verdict is not INSUFFICIENT else (),
    ), tuple(calls)


class _BackendFailure(Exception):
    def __init__(self, status: VerificationStatus) -> None:
        self.status = status


def simulate(dataset: SemanticDataset, loaded: dict[str, Any]) -> dict[str, Any]:
    """Return reproducible per-case decisions, metrics, and warm replay costs."""
    results: dict[str, Any] = {}
    case_ids = sorted(case.id for case in dataset.cases)
    references = {case.id: case.reference.verdict for case in dataset.cases}
    for name in (*BACKENDS, *POLICIES):
        observations: list[SemanticObservation] = []
        rows = []
        calls_total: Counter[str] = Counter()
        for case_id in case_ids:
            predictions = {
                backend: VerificationResult(
                    status=VerificationStatus(
                        loaded[backend]["rows"][case_id]["verification_status"]
                    ),
                    verdict=loaded[backend]["rows"][case_id]["predicted"],
                    verifier_id=BACKENDS[backend],
                    relevant_evidence_ids=("offline-decision",)
                    if loaded[backend]["rows"][case_id]["predicted"]
                    in ("supported", "contradicted")
                    else (),
                )
                for backend in BACKENDS
            }
            calls: tuple[str, ...]
            if name in BACKENDS:
                result, calls = predictions[name], (name,)
            else:
                result, calls = decide(name, predictions)
            calls_total.update(calls)
            latency = sum(loaded[backend]["rows"][case_id]["latency_ms"] for backend in calls)
            observations.append(SemanticObservation(references[case_id], result, latency))
            rows.append(
                {
                    "case_id": case_id,
                    "reference": references[case_id].value,
                    "status": result.status.value,
                    "verdict": result.verdict.value if result.verdict else None,
                    "calls": list(calls),
                    "warm_replay_ms": latency,
                }
            )
        metrics = semantic_metrics(observations)
        metrics["accuracy"] = metrics["end_to_end_correct_verdict_rate"]
        metrics["abstention_rate"] = {
            "numerator": sum(row["verdict"] == INSUFFICIENT.value for row in rows),
            "denominator": len(rows),
            "value": sum(row["verdict"] == INSUFFICIENT.value for row in rows) / len(rows),
        }
        metrics["backend_calls"] = dict(calls_total)
        metrics["escalation_rate"] = {
            "numerator": sum(len(row["calls"]) > 1 for row in rows),
            "denominator": len(rows),
            "value": sum(len(row["calls"]) > 1 for row in rows) / len(rows),
        }
        metrics["warm_replay_total_ms"] = sum(row["warm_replay_ms"] for row in rows)
        results[name] = {"metrics": metrics, "cases": rows}
    baseline = {row["case_id"]: row for row in results["minilm"]["cases"]}
    for name in POLICIES:
        results[name]["improvements"] = [
            row["case_id"]
            for row in results[name]["cases"]
            if row["verdict"] == row["reference"]
            and baseline[row["case_id"]]["verdict"] != row["reference"]
        ]
        results[name]["regressions"] = [
            row["case_id"]
            for row in results[name]["cases"]
            if row["verdict"] != row["reference"]
            and baseline[row["case_id"]]["verdict"] == row["reference"]
        ]
    return {
        "policy_version": POLICY_VERSION,
        "dataset_version": dataset.version,
        "dataset_sha256": loaded["rules"]["report"]["dataset_sha256"],
        "input_reports": {
            name: {"sha256": item["sha256"], "configuration": item["report"]["configuration"]}
            for name, item in loaded.items()
        },
        "configuration": {
            "failure_handling": "stop_on_called_failure",
            "execution": "sequential_warm_replay",
            "cold_starts_included": False,
            "orchestration_overhead_included": False,
        },
        "results": results,
    }


def write_simulation(directory: Path, payload: dict[str, Any]) -> None:
    """Write once beneath ignored data/processed, refusing aliases and overwrites."""
    if ".." in directory.parts:
        raise ValueError("parent traversal is forbidden")
    root = Path("data/processed").absolute()
    target = directory.absolute()
    if root not in target.parents or target.parent != root:
        raise ValueError("output must be a fresh direct child of data/processed")
    for path in (Path("data"), root, target):
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError("linked output paths are forbidden")
    root.mkdir(parents=True, exist_ok=True)
    target.mkdir(exist_ok=False)
    (target / "semantic_hybrid.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
