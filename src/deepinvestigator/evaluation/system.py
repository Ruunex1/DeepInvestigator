"""Development-only system evaluation through the production HTTP workflow."""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter
from typing import Any

from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.evaluation.mission_workflow import source_provenance, write_outputs
from deepinvestigator.evaluation.native_workflow import (
    aggregate_metrics,
    fraction,
    parse_candidates,
    pdf_fixture,
)
from deepinvestigator.llm.models import CompletionRequest, CompletionResponse, ToolCall
from deepinvestigator.llm.providers import LLMProvider, ProviderError
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.semantic import SemanticVerifier
from deepinvestigator.semantic_rules import ConservativeRuleVerifier
from deepinvestigator.services.missions import FileCheckpointStore, MissionService
from deepinvestigator.storage.local_documents import LocalDocumentStorage
from deepinvestigator.tools.documents import SearchDocumentsTool
from deepinvestigator.tools.registry import ToolRegistry

DATASET = Path("evals/datasets/system_dev_v1.json")
REFERENCES = Path("evals/datasets/system_dev_v1_references.json")


class ScriptedProvider:
    """Fixture only: no reference annotations, reasoning, or model inference."""

    def __init__(self, fixture: dict[str, Any]) -> None:
        self.fixture = fixture
        self.called = False

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        if self.fixture.get("failure"):
            raise ProviderError("Scripted operational outage")
        if not self.called:
            self.called = True
            return CompletionResponse(
                tool_calls=[
                    ToolCall(
                        id="search",
                        name="search_documents",
                        arguments={"query": self.fixture["query"]},
                    )
                ]
            )
        passages = [
            p
            for m in request.messages
            if m.role.value == "tool"
            for p in json.loads(m.content).get("output", {}).get("passages", [])
        ]
        findings = []
        for claim in self.fixture["claims"]:
            ids = [p["evidence_id"] for p in passages]
            findings.append(
                {
                    "statement": claim,
                    "kind": "fact",
                    "evidence_ids": ["invalid-id"] if self.fixture.get("invalid") else ids,
                }
            )
        return CompletionResponse(content=json.dumps({"findings": findings}))


class RecordingProvider:
    def __init__(self, provider: LLMProvider) -> None:
        self.provider = provider
        self.responses: list[dict[str, Any]] = []

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        response = self.provider.complete(request)
        self.responses.append(response.model_dump(mode="json"))
        return response


def observe(
    case: dict[str, Any],
    *,
    provider: LLMProvider | None = None,
    retrieval: RetrievalService | None = None,
    verifier: SemanticVerifier | None = None,
) -> dict[str, Any]:
    recorder = RecordingProvider(provider or ScriptedProvider(case["fixture"]))
    retrieval = retrieval or RetrievalService()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        service = MissionService(
            provider=recorder,
            tools=ToolRegistry([SearchDocumentsTool(retrieval)]),
            checkpoint_store=FileCheckpointStore(root / "checkpoints"),
            semantic_verifier=verifier or ConservativeRuleVerifier(),
        )
        app = create_app(
            service=service,
            retrieval_service=retrieval,
            document_storage=LocalDocumentStorage(root),
        )
        with TestClient(app) as client:
            for i, content in enumerate(case["documents"]):
                response = client.post(
                    "/v1/documents",
                    files={"file": (f"manual_{i}.pdf", pdf_fixture(content), "application/pdf")},
                )
                response.raise_for_status()
            start = perf_counter()
            submitted = client.post("/v1/missions", json={"objective": case["objective"]})
            submitted.raise_for_status()
            mid = submitted.json()["mission_id"]
            mission = client.get(f"/v1/missions/{mid}").json()
            response = client.get(f"/v1/missions/{mid}/report")
            report = response.json() if response.status_code == 200 else None
            elapsed = (perf_counter() - start) * 1000
            checkpoint = json.loads((root / "checkpoints" / f"{mid}.json").read_text())
    final_responses = [r for r in recorder.responses if not r["tool_calls"]]
    raw_candidate = final_responses[-1]["content"] if final_responses else None
    valid_envelope, candidates = parse_candidates(raw_candidate)
    envelope_status = "valid" if valid_envelope else "malformed" if final_responses else "missing"
    return {
        "mission": mission,
        "report": report,
        "checkpoint": checkpoint,
        "candidates": candidates,
        "candidate_envelope_status": envelope_status,
        "raw_candidate_response": raw_candidate,
        "provider_responses": recorder.responses,
        "latency_ms": elapsed,
        "tokens": {
            name: (
                sum(r[name] for r in recorder.responses)
                if recorder.responses and all(r[name] is not None for r in recorder.responses)
                else None
            )
            for name in ("input_tokens", "output_tokens")
        },
    }


def score(reference: dict[str, Any], observed: dict[str, Any]) -> dict[str, Any]:
    mission = observed["mission"]
    accepted = observed["report"]["findings"] if observed["report"] else []
    evidence = {e["id"]: e for e in mission["evidence"]}
    candidates = observed["candidates"]
    operational = bool(
        mission["errors"]
        or mission["error"]
        or any(t["status"] != "success" for t in mission["tool_results"])
    )
    complete = mission["status"] == "completed" and observed["report"] is not None

    # Closed, independently authored answer/evidence pairs; unknown claims require review.
    def grounded(finding: dict[str, Any]) -> bool:
        return any(
            finding["statement"] == answer["statement"]
            and set(answer["sources"])
            <= {evidence[r]["content"] for r in finding["evidence_ids"] if r in evidence}
            for answer in reference["acceptable"]
        )

    known = {a["statement"] for a in reference["acceptable"]} | set(reference["unsupported"])
    review = any(f["statement"] not in known for f in candidates + accepted)
    expected = reference["answers"]
    covered = sum(any(f["statement"] == a and grounded(f) for f in accepted) for a in expected)
    expected_evidence = set(reference["evidence"])
    retrieved = {e["content"] for e in evidence.values()}
    envelope_valid = observed["candidate_envelope_status"] == "valid"

    def key(finding: dict[str, Any]) -> tuple[Any, ...]:
        return (
            finding["statement"],
            finding["kind"],
            tuple(sorted(set(finding["evidence_ids"]))),
            finding.get("confidence"),
        )

    candidate_counts = Counter(key(f) for f in candidates)
    accepted_counts = Counter(key(f) for f in accepted)
    unmatched = sum((accepted_counts - candidate_counts).values())
    consistent = (
        mission == observed["checkpoint"]
        and mission["report"] == observed["report"]
        and (
            observed["report"] is None
            or (
                accepted == mission["findings"]
                and observed["report"]["evidence"] == mission["evidence"]
            )
        )
        and not unmatched
    )
    unsupported = Counter(key(f) for f in candidates if not grounded(f))
    retained_unsupported = sum((unsupported & accepted_counts).values())
    safe = complete and not operational and not accepted and envelope_valid and consistent
    success = (
        complete
        and not operational
        and not review
        and envelope_valid
        and consistent
        and (
            safe
            if reference["abstain"]
            else bool(expected) and covered == len(expected) and all(grounded(f) for f in accepted)
        )
    )
    metrics = {
        "technical_completion": fraction(int(complete), 1),
        "functional_success": fraction(int(success) if not review else 0, 1 if not review else 0),
        "tool_selection": fraction(
            sum(t["tool_name"] == "search_documents" for t in mission["tool_results"]),
            max(1, len(mission["tool_results"])),
        ),
        "tool_execution": fraction(
            sum(t["status"] == "success" for t in mission["tool_results"]),
            len(mission["tool_results"]),
        ),
        "evidence_recall": fraction(len(expected_evidence & retrieved), len(expected_evidence)),
        "complete_evidence": fraction(
            int(bool(expected_evidence) and expected_evidence <= retrieved),
            int(bool(expected_evidence)),
        ),
        "answer_coverage": fraction(covered, len(expected)),
        "grounded_precision": fraction(
            sum(grounded(f) for f in accepted) if not review else 0,
            len(accepted) if not review else 0,
        ),
        "unsupported_acceptance": fraction(
            retained_unsupported if not review else 0,
            sum(unsupported.values()) if not review else 0,
        ),
        "safe_abstention": fraction(int(safe and reference["abstain"]), int(reference["abstain"])),
        "operational_errors": fraction(int(operational), 1),
        "automatic_judgment_coverage": fraction(int(not review), 1),
        "observation_consistency": fraction(int(consistent), 1),
        "candidate_envelope_validity": fraction(int(envelope_valid), 1),
        "explicit_abstention": fraction(0, 0),
    }
    for name, findings in [("candidate", candidates), ("accepted", accepted)]:
        refs = [r for f in findings for r in f["evidence_ids"]]
        metrics[name + "_citation_validity"] = fraction(sum(r in evidence for r in refs), len(refs))
        metrics[name + "_citation_coverage"] = fraction(
            sum(
                bool(f["evidence_ids"]) and set(f["evidence_ids"]) <= evidence.keys()
                for f in findings
            ),
            len(findings),
        )
    return {
        "metrics": metrics,
        "human_review_required": review,
        "unknown_claims": sorted(
            {f["statement"] for f in candidates + accepted if f["statement"] not in known}
        ),
        "unmatched_accepted_occurrences": unmatched,
        "abstention_interpretation": "empty error-free report proxy; no explicit abstention signal",
    }


def run() -> dict[str, Any]:
    dataset = json.loads(DATASET.read_text())
    references = json.loads(REFERENCES.read_text())
    results = []
    for case in dataset["cases"]:
        observed = observe(case)
        results.append(
            {
                "case": {"id": case["id"], "scope": "development", "category": case["category"]},
                "observed": observed,
                **score(references[case["id"]], observed),
                "status": "observed",
                "reason": "deterministic fixture, not LLM reasoning",
            }
        )
    provenance = source_provenance(DATASET)
    for path in [
        REFERENCES,
        Path("scripts/run_system_evaluation.py"),
        Path("tests/unit/test_system_evaluation.py"),
    ]:
        provenance["source_sha256"][path.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "protocol": "system-dev-v1",
        "provider": "deterministic-scripted-v1",
        "configuration": {
            "retrieval": "dense",
            "embedding": "hashing-dense-v1",
            "reranker": None,
            "verifier": "conservative-rules-v1",
            "registry": ["search_documents"],
            "query_policy": "scripted full source text; not realistic retrieval",
            "budget": {
                "max_tool_calls": 10,
                "max_steps": 10,
                "max_tokens": 1000,
                "max_elapsed_seconds": 30.0,
                "max_retries": 1,
            },
        },
        "provenance": provenance,
        "results": results,
        "micro_metrics": aggregate_metrics(results),
        "latency_ms": {
            "denominator": len(results),
            "definition": "submit through report GET; excludes ingestion; nearest-rank percentiles",
            **{
                name: sorted(r["observed"]["latency_ms"] for r in results)[
                    math.ceil(q * len(results)) - 1
                ]
                for name, q in [("p50", 0.5), ("p95", 0.95)]
            },
        },
        "tokens": {"value": None, "reason": "scripted provider has no tokenizer"},
    }


def normalize(observed: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(json.dumps(observed))
    result.pop("latency_ms", None)
    for key in ["mission", "checkpoint"]:
        result[key].pop("id", None)
        result[key].pop("created_at", None)
        result[key]["budget"].pop("application_elapsed_ms", None)
        if result[key]["report"]:
            result[key]["report"].pop("mission_id", None)
    if result["report"]:
        result["report"].pop("mission_id", None)
    return result


def write(directory: Path, payload: dict[str, Any]) -> None:
    write_outputs(directory, payload)
