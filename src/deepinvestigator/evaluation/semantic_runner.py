"""Development-only semantic experiments with explicit isolated output."""

import hashlib
import inspect
import json
from pathlib import Path
from time import perf_counter
from typing import Any

from deepinvestigator.evaluation.mission_workflow import write_outputs as safe_write_outputs
from deepinvestigator.evaluation.semantic_dataset import SemanticDataset
from deepinvestigator.evaluation.semantic_metrics import SemanticObservation, semantic_metrics
from deepinvestigator.semantic import (
    SemanticVerifier,
    VerificationResult,
    VerificationStatus,
    validate_verification,
)


def evaluate(
    dataset: SemanticDataset,
    verifier: SemanticVerifier,
    *,
    backend_id: str,
    dataset_sha256: str,
    configuration: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Use development inputs only; references remain outside the verifier call."""
    rows = []
    observations = []
    # Avoid the label-grouped file order; only request content reaches the verifier.
    for case in sorted(
        dataset.cases,
        key=lambda item: hashlib.sha256(("semantic-eval-v1:" + item.id).encode()).hexdigest(),
    ):
        request = case.verifier_input()
        start = perf_counter()
        try:
            returned = verifier.verify(request)
            result = VerificationResult.model_validate(
                returned.model_dump(mode="python")
                if isinstance(returned, VerificationResult)
                else returned
            )
            validate_verification(request, result)
            if result.verifier_id != backend_id:
                raise ValueError("Verifier identity mismatch")
        except TimeoutError:
            result = VerificationResult(
                status=VerificationStatus.UNAVAILABLE,
                verifier_id=backend_id,
                diagnostic="Verification timed out.",
            )
        except Exception:
            result = VerificationResult(
                status=VerificationStatus.ERROR,
                verifier_id=backend_id,
                diagnostic="Verification failed or returned an invalid result.",
            )
        elapsed = (perf_counter() - start) * 1000
        observations.append(SemanticObservation(case.reference.verdict, result, elapsed))
        predicted = result.verdict.value if result.verdict else None
        expected = case.reference.verdict.value
        rows.append(
            {
                "case": {"id": case.id, "category": case.category, "scope": "development"},
                "status": "passed"
                if predicted == expected
                else "failed"
                if predicted is not None
                else "blocked",
                "reason": "correct"
                if predicted == expected
                else "incorrect"
                if predicted is not None
                else "operational failure",
                "expected": expected,
                "predicted": predicted,
                "verification_status": result.status.value,
                "relevant_evidence_ids": list(result.relevant_evidence_ids),
                "diagnostic": result.diagnostic,
                "latency_ms": elapsed,
            }
        )
    return {
        "protocol": "semantic-development-eval-v1",
        "dataset_version": dataset.version,
        "dataset_sha256": dataset_sha256,
        "backend": backend_id,
        "configuration": configuration or {},
        "case_order": "sha256-id-order-v1",
        "results": rows,
        "metrics": semantic_metrics(observations),
    }


def run_development(
    path: Path,
    verifier: SemanticVerifier,
    *,
    backend_id: str,
    configuration: dict[str, Any] | None = None,
) -> dict[str, Any]:
    raw = path.read_bytes()
    # Dataset contract permits only the development split; never run candidate held-out here.
    module = inspect.getmodule(type(verifier))
    source_path = Path(module.__file__) if module is not None and module.__file__ else None
    source_hash = (
        hashlib.sha256(source_path.read_bytes()).hexdigest()
        if source_path and source_path.is_file()
        else None
    )
    return evaluate(
        SemanticDataset.model_validate_json(raw),
        verifier,
        backend_id=backend_id,
        dataset_sha256=hashlib.sha256(raw).hexdigest(),
        configuration={
            **(configuration or {}),
            "verifier_version": backend_id,
            "verifier_source_sha256": source_hash,
            "runner_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        },
    )


def write_report(directory: Path, report: dict[str, Any]) -> None:
    """Reuse guarded ignored-directory creation; refuse existing destinations."""
    safe_write_outputs(directory, report)
    with (directory / "mission_workflow.md").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write("\n## Semantic metrics\n\n```json\n")
        stream.write(json.dumps(report["metrics"], indent=2, sort_keys=True))
        stream.write("\n```\n")
