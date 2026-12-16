"""Independent offline observations and metrics for the native mission workflow."""

from __future__ import annotations

import hashlib
import inspect
import json
import math
import os
import subprocess
import tempfile
from collections import Counter
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from deepinvestigator.domain.models import MissionBudget
from deepinvestigator.evaluation.mission_workflow import write_outputs as safe_write_outputs
from deepinvestigator.llm.models import CompletionRequest, CompletionResponse, ToolCall
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.semantic import (
    SemanticVerdict,
    VerificationRequest,
    VerificationResult,
    VerificationStatus,
)
from deepinvestigator.services.missions import FileCheckpointStore
from deepinvestigator.tools.documents import SearchDocumentsTool

DATASET = Path("evals/datasets/mission_native_workflow_dev_v2.json")
PROTOCOL = "native-mission-eval-v2"


class _StructuralOnlyVerifier:
    """Historical V2 evaluation only: preserve its structural-citation metric.

    This is never selected by the application; it makes no semantic claim and
    must not be used to score semantic grounding.
    """

    verifier_id = "historical-structural-only-eval-v2"

    def verify(self, request: VerificationRequest) -> VerificationResult:
        return VerificationResult(
            status=VerificationStatus.COMPLETED,
            verdict=SemanticVerdict.SUPPORTED,
            relevant_evidence_ids=tuple(item.evidence_id for item in request.evidence),
            verifier_id=self.verifier_id,
        )


def pdf_fixture(text: str) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 40 100 Td ({text}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class ScriptedProvider:
    """Scripted responses access only observed tool outputs, never references."""

    def __init__(self, queries: list[str], response: str) -> None:
        self.queries, self.response = queries, response
        self.requests: list[CompletionRequest] = []
        self.final_response: str | None = None

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        self.requests.append(request.model_copy(deep=True))
        if len(self.requests) == 1:
            return CompletionResponse(
                tool_calls=[
                    ToolCall(id=f"call-{i}", name="search_documents", arguments={"query": query})
                    for i, query in enumerate(self.queries)
                ]
            )
        ids: list[str] = []
        for message in request.messages:
            if message.role.value == "tool":
                result = json.loads(message.content)
                for passage in result.get("output", {}).get("passages", []):
                    if passage["evidence_id"] not in ids:
                        ids.append(passage["evidence_id"])
        if self.response == "malformed":
            self.final_response = '{"findings": ['
        else:
            choices: dict[str, list[list[str]]] = {
                "empty": [],
                "valid": [["first"]],
                "multicite": [["first", "second"]],
                "unknown": [["unknown"]],
                "uncited": [[]],
                "mixed_citations": [["first", "unknown"]],
                "duplicate_citations": [["first", "first"]],
                "mixed_findings": [["first"], ["unknown"]],
            }
            selected = choices[self.response]
            refs = {
                "first": ids[0] if ids else "missing-observed-id",
                "second": ids[1] if len(ids) > 1 else "missing-second-id",
                "unknown": "unknown-evidence-id",
            }
            self.final_response = json.dumps(
                {
                    "findings": [
                        {
                            "statement": f"Synthetic observation {i}",
                            "kind": "fact",
                            "evidence_ids": [refs[key] for key in group],
                        }
                        for i, group in enumerate(selected)
                    ]
                }
            )
        return CompletionResponse(content=self.final_response)


def observe(case: dict[str, Any]) -> dict[str, Any]:
    """Execute a fresh default app and capture only synthetic, local observations."""
    provider = ScriptedProvider(case["queries"], case["response"])
    retrieval = RetrievalService()
    fault = case.get("fault")
    original_search = retrieval.search
    original_execute = SearchDocumentsTool.execute
    calls = 0
    native_results: list[dict[str, Any]] = []

    def injected_search(query: str, limit: int = 5) -> Any:
        nonlocal calls
        calls += 1
        if fault == "failure":
            raise RuntimeError("synthetic retrieval failure")
        result = original_search(query, limit)
        if fault == "conflict" and calls == 2 and result:
            return [result[0].model_copy(update={"content": "synthetic conflicting content"})]
        return result

    def injected_execute(tool: SearchDocumentsTool, args: Any) -> Any:
        result = original_execute(tool, args)
        if fault == "malformed" and result.status.value == "success":
            result.output["passages"].append({})
        native_results.append(result.model_dump(mode="json"))
        return result

    with tempfile.TemporaryDirectory() as directory:
        isolated = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("DEEPINVESTIGATOR_") and not key.startswith("AWS_")
        }
        isolated.update(
            {"DEEPINVESTIGATOR_LLM_PROVIDER": "mock", "DEEPINVESTIGATOR_DOCUMENT_STORAGE": "local"}
        )
        with patch.dict(os.environ, isolated, clear=True):
            from deepinvestigator.api.app import create_app

            app = create_app(
                retrieval_service=retrieval,
                semantic_verifier=_StructuralOnlyVerifier(),
            )
        endpoint = next(
            route.endpoint
            for route in app.routes
            if isinstance(route, APIRoute)
            and route.path == "/v1/missions"
            and "POST" in (route.methods or set())
        )
        service = inspect.getclosurevars(endpoint).nonlocals["mission_service"]
        service._provider = provider
        service._store = FileCheckpointStore(Path(directory))
        if "max_tool_calls" in case:
            service._default_budget.max_tool_calls = case["max_tool_calls"]
        client = TestClient(app)
        for index, text in enumerate(
            (
                "Operating temperature limit is 80 degrees.",
                "Temperature limit inspection occurs weekly.",
            )
        ):
            response = client.post(
                "/v1/documents",
                files={"file": (f"synthetic_{index}.pdf", pdf_fixture(text), "application/pdf")},
            )
            if response.status_code != 200:
                raise RuntimeError("Synthetic document ingestion failed")
        with (
            patch.object(retrieval, "search", side_effect=injected_search),
            patch.object(SearchDocumentsTool, "execute", injected_execute),
        ):
            response = client.post(
                "/v1/missions", json={"objective": "Investigate the synthetic manual."}
            )
        if response.status_code != 202:
            raise RuntimeError("Mission submission failed")
        mission_id = response.json()["mission_id"]
        mission = client.get(f"/v1/missions/{mission_id}").json()
        report_response = client.get(f"/v1/missions/{mission_id}/report")
        report = report_response.json() if report_response.status_code == 200 else None
        checkpoint = json.loads(
            (Path(directory) / f"{mission_id}.json").read_text(encoding="utf-8")
        )
    return {
        "status": mission["status"],
        "tool_results": mission["tool_results"],
        "native_results_before_validation": native_results,
        "evidence": mission["evidence"],
        "findings": mission["findings"],
        "report": report,
        "checkpoint": checkpoint,
        "candidate_response": provider.final_response,
        "tool_calls_used": mission["budget"]["tool_calls_used"],
    }


def fraction(numerator: int, denominator: int) -> dict[str, Any]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
        "applicability": "applicable" if denominator else "unavailable",
    }


def eligible_native_batches(
    raw_results: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Independent atomic eligibility oracle over observed native tool outputs."""
    eligible: dict[str, dict[str, Any]] = {}
    expected_results = []
    for result in raw_results:
        if result.get("status") != "success":
            expected_results.append(result)
            continue
        pending = dict(eligible)
        passages = result.get("output", {}).get("passages")
        valid = (
            result.get("tool_name") == "search_documents"
            and isinstance(passages, list)
            and len(passages) <= 10
        )
        for item in passages if isinstance(passages, list) else []:
            if not isinstance(item, dict):
                valid = False
                break
            names = ("evidence_id", "document_id", "filename", "content")
            if not all(isinstance(item.get(key), str) and item[key].strip() for key in names):
                valid = False
                break
            page, score, source = (
                item.get("page_number"),
                item.get("score"),
                item.get("source_reference"),
            )
            if (
                not isinstance(page, int)
                or isinstance(page, bool)
                or page < 1
                or isinstance(score, bool)
                or not isinstance(score, (int, float))
                or not math.isfinite(score)
                or not -1 <= score <= 1
                or (source is not None and not isinstance(source, str))
            ):
                valid = False
                break
            prior = pending.get(item["evidence_id"])
            immutable = ("document_id", "filename", "page_number", "content", "source_reference")
            if prior is not None and any(prior.get(key) != item.get(key) for key in immutable):
                valid = False
                break
            if prior is None:
                pending[item["evidence_id"]] = item
        if valid:
            eligible = pending
            expected_results.append(result)
        else:
            expected_results.append(
                {
                    "tool_name": "search_documents",
                    "status": "failure",
                    "output": {},
                    "error": "Document evidence validation failed",
                }
            )
    return eligible, expected_results


def parse_candidates(content: str | None) -> tuple[bool, list[dict[str, Any]]]:
    """Independent shape oracle; no production parser or verifier is called."""
    try:
        data = json.loads(content or "")
        if (
            not isinstance(data, dict)
            or set(data) != {"findings"}
            or not isinstance(data["findings"], list)
            or len(data["findings"]) > 50
        ):
            return False, []
        normalized_findings = []
        for finding in data["findings"]:
            if (
                not isinstance(finding, dict)
                or not {"statement", "kind"} <= set(finding)
                or not set(finding) <= {"statement", "kind", "evidence_ids", "confidence"}
                or not isinstance(finding.get("statement"), str)
                or not isinstance(finding.get("kind"), str)
                or not isinstance(finding.get("evidence_ids", []), list)
                or not all(isinstance(item, str) for item in finding.get("evidence_ids", []))
            ):
                return False, []
            confidence = finding.get("confidence")
            if confidence is not None and (
                isinstance(confidence, bool)
                or not isinstance(confidence, (int, float))
                or not 0 <= confidence <= 1
            ):
                return False, []
            normalized_findings.append({**finding, "evidence_ids": finding.get("evidence_ids", [])})
        return True, normalized_findings
    except (ValueError, TypeError):
        return False, []


def score(case: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]:
    """Block malformed/missing observations instead of scoring them as passes."""
    try:
        return _score_observation(case, observation)
    except (KeyError, TypeError, IndexError, ValueError):
        return {
            "status": "blocked",
            "reason": "Required mission observations malformed or missing.",
            "metrics": {},
        }


def _score_observation(case: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]:
    """Score observed data against declared expected results and independent metrics."""
    required = {
        "status",
        "tool_results",
        "native_results_before_validation",
        "evidence",
        "findings",
        "report",
        "checkpoint",
        "candidate_response",
        "tool_calls_used",
    }
    checkpoint_data = observation.get("checkpoint")
    report_data = observation.get("report")
    if (
        not required <= observation.keys()
        or not isinstance(checkpoint_data, dict)
        or not {"id", "status", "budget", "tool_results", "evidence", "findings"}
        <= checkpoint_data.keys()
        or not isinstance(checkpoint_data.get("budget"), dict)
        or "tool_calls_used" not in checkpoint_data.get("budget", {})
        or any(
            not isinstance(observation.get(name), list)
            for name in ("tool_results", "native_results_before_validation", "evidence", "findings")
        )
        or (
            report_data is not None
            and (
                not isinstance(report_data, dict)
                or not {"mission_id", "evidence", "findings"} <= report_data.keys()
            )
        )
    ):
        return {
            "status": "blocked",
            "reason": "Required mission observations missing.",
            "metrics": {},
        }
    results = observation["tool_results"]
    native_results = observation["native_results_before_validation"]
    eligible, expected_tool_results = eligible_native_batches(native_results)
    evidence = {e["id"]: e for e in observation["evidence"]}
    valid_envelope, candidates = parse_candidates(observation["candidate_response"])
    accepted = observation["findings"]
    actual_ids = set(evidence)
    candidate_refs = [ref for item in candidates for ref in item["evidence_ids"]]
    accepted_facts = [item for item in accepted if item["kind"] in ("fact", "observation")]
    accepted_refs = [ref for item in accepted for ref in item["evidence_ids"]]
    factual = [item for item in candidates if item["kind"] in ("fact", "observation")]

    def normalized(item: dict[str, Any]) -> tuple[str, str, tuple[str, ...], float | None]:
        return (
            item["statement"],
            item["kind"],
            tuple(dict.fromkeys(item["evidence_ids"])),
            item.get("confidence"),
        )

    accepted_counts = Counter(normalized(item) for item in accepted)
    valid = [
        item
        for item in candidates
        if item["statement"].strip()
        and item["evidence_ids"]
        and set(item["evidence_ids"]) <= set(eligible)
    ]
    invalid = [item for item in candidates if item not in valid]
    preserved = sum((Counter(normalized(item) for item in valid) & accepted_counts).values())
    invalid_accepted = sum(
        (Counter(normalized(item) for item in invalid) & accepted_counts).values()
    )
    provenance = sum(
        1
        for identifier, item in evidence.items()
        if identifier in eligible
        and item.get("source")
        == (eligible[identifier].get("source_reference") or eligible[identifier]["filename"])
        and all(
            item.get(k) == eligible[identifier].get(v)
            for k, v in (
                ("document_id", "document_id"),
                ("page_number", "page_number"),
                ("filename", "filename"),
                ("content", "content"),
                ("source_reference", "source_reference"),
            )
        )
        and item.get("retrieval_score") == eligible[identifier].get("score")
    )
    expected = case["expected"]
    envelope_applicable = expected.get("envelope_applicable", True)
    metrics = {
        "evidence_propagation": fraction(len(actual_ids & eligible.keys()), len(eligible)),
        "evidence_provenance": fraction(provenance, len(evidence)),
        "candidate_citation_resolution": fraction(
            sum(ref in actual_ids for ref in candidate_refs), len(candidate_refs)
        ),
        "candidate_citation_coverage": fraction(
            sum(bool(item["evidence_ids"]) for item in factual), len(factual)
        ),
        "invalid_finding_rejection": fraction(len(invalid) - invalid_accepted, len(invalid)),
        "valid_finding_preservation": fraction(preserved, len(valid)),
        "accepted_citation_resolution": fraction(
            sum(ref in actual_ids for ref in accepted_refs), len(accepted_refs)
        ),
        "accepted_citation_coverage": fraction(
            sum(bool(item["evidence_ids"]) for item in accepted_facts), len(accepted_facts)
        ),
        "structured_envelope_validity": fraction(
            int(valid_envelope) if envelope_applicable else 0, int(envelope_applicable)
        ),
        "workflow_completion": fraction(int(observation["status"] == expected["status"]), 1),
        "ordinary_completion": fraction(
            int(observation["status"] == "completed")
            if case["scope"] == "ordinary" and expected["status"] == "completed"
            else 0,
            int(case["scope"] == "ordinary" and expected["status"] == "completed"),
        ),
        "controlled_outcome": fraction(
            int(observation["status"] == expected["status"])
            if case["scope"] == "fault_injection" or expected["status"] != "completed"
            else 0,
            int(case["scope"] == "fault_injection" or expected["status"] != "completed"),
        ),
    }
    report, checkpoint = observation["report"], observation["checkpoint"]
    checks = {
        "expected_lifecycle": observation["status"] == expected["status"],
        "expected_tool_statuses": [item["status"] for item in results] == expected["tool_statuses"],
        "expected_evidence_count": len(evidence) == expected["evidence"],
        "expected_accepted_count": len(accepted) == expected["accepted"],
        "report_present": report is not None,
        "checkpoint_evidence": checkpoint["evidence"] == observation["evidence"],
        "checkpoint_findings": checkpoint["findings"] == accepted,
        "checkpoint_status": checkpoint.get("status") == observation["status"],
        "checkpoint_tool_results": checkpoint.get("tool_results") == results,
        "checkpoint_budget": checkpoint.get("budget", {}).get("tool_calls_used")
        == observation.get("tool_calls_used"),
        "executed_budget": observation["tool_calls_used"] == len(native_results) == len(results),
        "configured_budget": checkpoint.get("budget", {}).get("max_tool_calls")
        == case.get("max_tool_calls", 10),
        "within_tool_budget": observation["tool_calls_used"]
        <= checkpoint.get("budget", {}).get("max_tool_calls", -1),
        "independent_tool_results": results == expected_tool_results,
        "checkpoint_identity": isinstance(checkpoint.get("id"), str) and bool(checkpoint.get("id")),
    }
    if report is not None:
        checks.update(
            {
                "report_evidence": report["evidence"] == observation["evidence"],
                "report_findings": report["findings"] == accepted,
                "report_identity": report.get("mission_id") == checkpoint.get("id"),
            }
        )
    if envelope_applicable:
        checks["candidate_response_present"] = observation["candidate_response"] is not None
        checks["expected_envelope_validity"] = valid_envelope == expected.get(
            "envelope_valid", True
        )
    if expected.get("scores_differ"):
        scores: dict[str, set[float]] = {}
        for result in results:
            for passage in result["output"].get("passages", []):
                scores.setdefault(passage["evidence_id"], set()).add(passage["score"])
        checks["query_dependent_score_change"] = any(len(values) > 1 for values in scores.values())
    checks.update(
        {
            "evidence_set": actual_ids == set(eligible),
            "evidence_ids_unique": len(evidence) == len(observation["evidence"]),
            "evidence_provenance": provenance == len(evidence),
            "invalid_findings_rejected": invalid_accepted == 0,
            "valid_findings_preserved": preserved == len(valid),
            "no_unexpected_findings": len(accepted) == preserved,
        }
    )
    return {
        "status": "passed" if all(checks.values()) else "failed",
        "reason": "All checks satisfied."
        if all(checks.values())
        else "Failed checks: " + ", ".join(name for name, valid in checks.items() if not valid),
        "assertions": checks,
        "metrics": metrics,
        "envelope_valid": valid_envelope,
        "candidate_findings": candidates,
    }


def run(dataset_path: Path = DATASET) -> dict[str, Any]:
    raw = dataset_path.read_bytes()
    dataset = json.loads(raw)
    cases = dataset["cases"]
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("dataset requires unique cases")
    items = []
    for case in cases:
        try:
            observation = observe(case)
        except Exception:
            observation = {"error": "Native case execution failed; details withheld."}
        decision = score(case, observation)
        items.append({"case": case | {"category": case["id"]}, "observed": observation, **decision})
    totals = aggregate_metrics(items)
    paths = sorted(Path("src/deepinvestigator").rglob("*.py")) + [
        dataset_path,
        Path("pyproject.toml"),
        Path("uv.lock"),
        Path("scripts/run_native_mission_workflow_evaluation.py"),
        Path("tests/unit/test_native_workflow_evaluation.py"),
        Path("tests/unit/test_grounding.py"),
        Path("tests/unit/test_document_search_tool.py"),
        Path("tests/unit/test_missions.py"),
        Path("tests/unit/test_bedrock_provider.py"),
        Path("tests/unit/test_ollama_provider.py"),
    ]
    git = ["git", "-c", "safe.directory=" + str(Path.cwd()).replace("\\", "/")]
    revision = subprocess.run(
        git + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    dirty = bool(
        subprocess.run(
            git + ["status", "--porcelain", "--untracked-files=all", "--", *map(str, paths)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    )
    counts = {
        scope: {
            status: sum(
                item["status"] == status and item["case"]["scope"] == scope for item in items
            )
            for status in ("passed", "failed", "blocked", "not_applicable")
        }
        for scope in ("ordinary", "fault_injection")
    }
    return {
        "protocol": PROTOCOL,
        "dataset_version": dataset["version"],
        "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "configuration": {
            "provider": "scripted-offline-v1",
            "model": "mock-model",
            "retrieval": "hashing-dense-v1",
            "pypdf_version": version("pypdf"),
            "chunking": "word-window-v1",
            "chunk_words": 80,
            "embedding_dimensions": 256,
            "default_mission_budget": MissionBudget().model_dump(),
        },
        "provenance": {
            "base_revision": revision,
            "source_dirty": dirty,
            "source_sha256": {
                path.as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths
            },
        },
        "results": items,
        "counts_by_scope": counts,
        "micro_metrics": totals,
    }


def aggregate_metrics(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Micro-aggregate raw counts; unavailable and blocked cases add no denominator."""
    totals: dict[str, dict[str, int]] = {}
    for item in items:
        for name, value in item["metrics"].items():
            metric = totals.setdefault(name, {"numerator": 0, "denominator": 0})
            metric["numerator"] += value["numerator"]
            metric["denominator"] += value["denominator"]
    return {
        name: fraction(value["numerator"], value["denominator"]) for name, value in totals.items()
    }


def normalize(report: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(json.dumps(report))
    for item in result["results"]:
        checkpoint = item["observed"].get("checkpoint")
        if checkpoint is None:
            continue
        checkpoint.pop("id", None)
        checkpoint.pop("created_at", None)
        checkpoint["budget"].pop("application_elapsed_ms", None)
        if checkpoint["report"] is not None:
            checkpoint["report"].pop("mission_id", None)
        report_data = item["observed"]["report"]
        if report_data is not None:
            report_data.pop("mission_id", None)
    return result


def write(directory: Path, payload: dict[str, Any]) -> None:
    safe_write_outputs(directory, payload)
    with (directory / "mission_workflow.md").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write("\n## Micro-aggregated metrics\n\n")
        for name, metric in payload["micro_metrics"].items():
            stream.write(
                f"- {name}: {metric['numerator']}/{metric['denominator']} "
                f"({metric['applicability']})\n"
            )
