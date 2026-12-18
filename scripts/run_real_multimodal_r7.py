"""Sequential, resumable real R7 campaign. Importing this module performs no inference."""

import argparse
import copy
import json
import os
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.domain.models import Finding, MissionBudget
from deepinvestigator.evaluation.evidence_safety_v2 import GuardedMiniLMV2Verifier
from deepinvestigator.evaluation.ollama_runtime import (
    OllamaMemoryMonitor,
    available_physical_ram_bytes,
)
from deepinvestigator.llm.models import CompletionRequest, CompletionResponse
from deepinvestigator.llm.providers import OllamaProvider
from deepinvestigator.semantic_config import SemanticSettings
from deepinvestigator.services.config import MissionSettings
from deepinvestigator.services.grounding import FindingsOutput, verify_findings
from deepinvestigator.services.missions import FileCheckpointStore

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "evals/datasets/real_multimodal_r7_v1.json"
REFERENCES = ROOT / "evals/datasets/real_multimodal_r7_v1_references.json"
MODEL = "qwen2.5:7b"
GENERATION = {
    "temperature": 0,
    "seed": 42,
    "num_ctx": 8192,
    "num_predict": 768,
    "num_gpu": 0,
    "num_thread": 4,
}


class RecordingProvider:
    structured_finalization = True

    def __init__(self) -> None:
        self.native = OllamaProvider(timeout_seconds=360, generation=GENERATION, keep_alive="5m")
        self.requests: list[dict[str, Any]] = []
        self.responses: list[dict[str, Any]] = []

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        self.requests.append(
            {
                "tool_names": [item.name for item in request.tools],
                "final_schema": request.response_schema is not None,
                "message_count": len(request.messages),
            }
        )
        response = self.native.complete(request)
        self.responses.append(response.model_dump(mode="json"))
        return response


def snapshot_trace(provider: RecordingProvider) -> dict[str, list[dict[str, Any]]]:
    """Freeze nested request/response values before the next mission clears them."""
    return {
        "requests": copy.deepcopy(provider.requests),
        "responses": copy.deepcopy(provider.responses),
    }


def effective_semantic_metadata(settings: SemanticSettings, verifier_id: str) -> dict[str, Any]:
    """Record effective selection without private absolute snapshot paths."""
    return {
        "backend": settings.backend,
        "snapshot_revision": settings.snapshot.name,
        "threads": settings.threads,
        "verifier_id": verifier_id,
    }


def load_cases(split: str) -> list[dict[str, Any]]:
    payload = json.loads(DATASET.read_text(encoding="utf-8"))
    cases = [case for case in payload["cases"] if case["split"] == split]
    if len(cases) != 6 or len({case["id"] for case in cases}) != 6:
        raise ValueError("R7 split must contain six unique cases")
    return cases


def select_cases(split: str, case_id: str | None) -> list[dict[str, Any]]:
    cases = load_cases(split)
    if case_id is None:
        return cases
    if split != "development":
        raise ValueError("Single-case smoke selection is development-only")
    selected = [case for case in cases if case["id"] == case_id]
    if len(selected) != 1:
        raise ValueError("Unknown development case ID")
    return selected


def ratio(numerator: int, denominator: int) -> dict[str, int | float | None]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": numerator / denominator if denominator else None,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    references = json.loads(REFERENCES.read_text(encoding="utf-8"))["references"]
    completed = sum(row["status"] == "completed" for row in rows)
    tool_correct = sum(
        sorted(item["tool_name"] for item in row["tool_results"])
        == sorted(references[row["id"]]["tools"])
        for row in rows
    )
    tool_results = [result for row in rows for result in row["tool_results"]]
    dependent = [row for row in rows if references[row["id"]].get("dependent_rounds")]
    candidate_count = sum(len(row["candidates"]) for row in rows)
    expected_count = sum(len(references[row["id"]]["expected_claims"]) for row in rows)
    valid_citations = sum(
        bool(candidate.get("evidence_ids"))
        and set(candidate["evidence_ids"]) <= {e["id"] for e in row["evidence"]}
        for row in rows
        for candidate in row["candidates"]
    )
    review_metrics = {
        name: ratio(0, denominator) | {"numerator": None, "rate": None}
        for name, denominator in {
            "evidence_recall": expected_count,
            "provenance_correctness": sum(len(row["evidence"]) for row in rows),
            "accepted_atomic_claim_precision": sum(len(row["findings"]) for row in rows),
            "accepted_atomic_claim_recall": expected_count,
            "supported_claim_preservation": expected_count,
            "unsupported_claim_acceptance": sum(
                len(references[row["id"]].get("unsupported", [])) for row in rows
            ),
            "numerical_verification_correctness": sum(
                row["modality"] in ("analytics", "combined") for row in rows
            ),
            "visual_verification_correctness": sum(
                row["modality"] in ("visual", "combined") for row in rows
            ),
            "correct_abstention": sum(row["modality"] == "abstention" for row in rows),
            "operational_verification_failures": candidate_count,
            "potential_semantic_false_rejections": candidate_count,
            "unsupported_cross_dataset_relationships": sum(
                row["modality"] in ("combined", "abstention") for row in rows
            ),
        }.items()
    }
    return {
        "technical_completion": ratio(completed, len(rows)),
        "tool_selection_correctness": ratio(tool_correct, len(rows)),
        "tool_execution_success": ratio(
            sum(result["status"] == "success" for result in tool_results), len(tool_results)
        ),
        "dependent_round_success": ratio(
            sum(row["rounds"] >= 3 and row["status"] == "completed" for row in dependent),
            len(dependent),
        ),
        "candidate_citation_validity": ratio(valid_citations, candidate_count),
        "accepted_claim_count": sum(len(row["findings"]) for row in rows),
        "manual_review_metrics": review_metrics,
        "independent_judgment_status": None,
    }


def atomic_write(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def run(
    split: str,
    output_dir: Path,
    asset_id: str | None,
    resume: bool,
    case_id: str | None = None,
) -> None:
    cases = select_cases(split, case_id)
    scope = "development smoke; not full benchmark metrics" if case_id else "full split"
    if resume:
        if not output_dir.is_dir():
            raise FileNotFoundError(output_dir)
    else:
        output_dir.mkdir(parents=True, exist_ok=False)
    completed_path = output_dir / "completed.json"
    if completed_path.exists():
        state = json.loads(completed_path.read_text(encoding="utf-8"))
        if (
            state["split"] != split
            or state["dataset_version"] != "real-multimodal-r7-v1"
            or state.get("scope", "full split") != scope
            or state.get("case_id") != case_id
        ):
            raise ValueError("Output does not match requested split")
        rows = state["cases"]
    else:
        rows = []
    done = {row["id"] for row in rows}
    if len(done) != len(rows) or not done <= {case["id"] for case in cases}:
        raise ValueError("Invalid completed-case state")
    if (output_dir / "active.json").exists():
        raise RuntimeError("Interrupted mission exists; inspect checkpoint before manual recovery")
    required_environment = {
        "DEEPINVESTIGATOR_LLM_PROVIDER": "ollama",
        "DEEPINVESTIGATOR_LLM_MODEL_ID": MODEL,
        "DEEPINVESTIGATOR_RETRIEVAL_MODE": "hybrid",
        "DEEPINVESTIGATOR_EMBEDDING_BACKEND": "minilm-l6-v2",
        "DEEPINVESTIGATOR_RERANKER": "none",
        "DEEPINVESTIGATOR_SEMANTIC_BACKEND": "guarded-minilm-v2",
    }
    for key, value in required_environment.items():
        if os.getenv(key) != value:
            raise ValueError(f"R7 requires {key}={value}")
    if not os.getenv("DEEPINVESTIGATOR_MISSION_VISION_MANIFEST"):
        raise ValueError("Explicit private approved vision manifest is required")
    settings = MissionSettings.from_environment()
    if not settings.iterative or settings.max_rounds != 4 or settings.max_steps != 10:
        raise ValueError("R7 requires iterative=true, max_rounds=4, max_steps=10")
    if settings.analytics_directory is None or not settings.vision_enabled:
        raise ValueError("R7 requires analytics and native vision composition")
    if not asset_id or not asset_id.startswith("asset_"):
        raise ValueError("Supply one approved opaque --asset-id; no image paths in objectives")
    if available_physical_ram_bytes() < 8 * 1024**3:
        raise RuntimeError("At least 8 GiB available RAM required before model loading")
    provider = RecordingProvider()
    with patch("deepinvestigator.api.app.create_llm_provider", return_value=provider):
        app = create_app(mission_settings=settings)
    service = app.state.mission_service
    semantic = SemanticSettings.from_environment()
    if not isinstance(service._semantic_verifier, GuardedMiniLMV2Verifier):
        raise RuntimeError("Configured guarded semantic verifier failed to initialize")
    semantic_metadata = effective_semantic_metadata(
        semantic, service._semantic_verifier.verifier_id
    )
    service._store = FileCheckpointStore(output_dir / "checkpoints")
    service._default_budget = MissionBudget(
        max_steps=10,
        max_tool_calls=4,
        max_tokens=20_000,
        max_elapsed_seconds=900,
        max_retries=0,
    )
    with TestClient(app) as client:
        for manual in sorted((ROOT / "data/corpus").glob("manual_?_rev2.pdf")):
            with manual.open("rb") as source:
                response = client.post(
                    "/v1/documents", files={"file": (manual.name, source, "application/pdf")}
                )
            response.raise_for_status()
        for case in cases:
            if case["id"] in done:
                continue
            objective = case["objective"].replace("{asset_id}", asset_id)
            marker = output_dir / "active.json"
            atomic_write(marker, {"id": case["id"], "state": "started"})
            provider.requests.clear()
            provider.responses.clear()
            monitor = OllamaMemoryMonitor()
            monitor.start()
            began = time.perf_counter()
            try:
                mission = service.submit(objective)
            finally:
                resources = monitor.stop()
            final = mission.execution.final if mission.execution else None
            candidates: list[dict[str, Any]] = []
            if final is not None:
                try:
                    candidates = [
                        finding.model_dump(mode="json")
                        for finding in FindingsOutput.model_validate_json(final.content).findings
                    ]
                except ValueError:
                    pass
            trace = snapshot_trace(provider)
            row = {
                "id": case["id"],
                "modality": case["modality"],
                "status": mission.status.value,
                "error": mission.error,
                "errors": mission.errors,
                "rounds": mission.execution.rounds if mission.execution else 0,
                **trace,
                "finalization_mode": service._finalization_mode,
                "tool_results": [r.model_dump(mode="json") for r in mission.tool_results],
                "evidence": [e.model_dump(mode="json") for e in mission.evidence],
                "candidates": candidates,
                "structural_checks": [
                    {
                        "statement": candidate["statement"],
                        "valid": bool(
                            verify_findings(
                                [Finding.model_validate(candidate)],
                                mission.evidence,
                            )
                        ),
                    }
                    for candidate in candidates
                ],
                "verification_outcomes": service._verification_records.copy(),
                "findings": [f.model_dump(mode="json") for f in mission.findings],
                "report": mission.report.model_dump(mode="json") if mission.report else None,
                "budget": mission.budget.model_dump(mode="json"),
                "latency_seconds": time.perf_counter() - began,
                "resource_usage": resources,
            }
            rows.append(row)
            atomic_write(
                completed_path,
                {
                    "dataset_version": "real-multimodal-r7-v1",
                    "split": split,
                    "scope": scope,
                    "case_id": case_id,
                    "semantic_configuration": semantic_metadata,
                    "cases": rows,
                    "metrics": summarize(rows),
                },
            )
            marker.unlink()
            if mission.status.value in {"failed", "budget_exhausted"} or any(
                "unavailable" in error.lower() for error in mission.errors
            ):
                raise RuntimeError("Stop: infrastructure, verification, or budget failure")
            if case["modality"] == "abstention" and mission.findings:
                raise RuntimeError("Stop: potential unsafe acceptance requires manual review")
            if available_physical_ram_bytes() < 4 * 1024**3:
                raise RuntimeError("Stop: available RAM fell below 4 GiB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "final"), required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--asset-id")
    parser.add_argument("--case-id", help="Development-only single-case smoke ID")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    run(args.split, args.output_dir, args.asset_id, args.resume, args.case_id)


if __name__ == "__main__":
    main()
