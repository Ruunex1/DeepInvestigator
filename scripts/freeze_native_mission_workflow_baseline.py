"""Verify two clean-revision native reports before explicit baseline publication."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from importlib.metadata import version
from pathlib import Path
from typing import Any
from uuid import UUID

import deepinvestigator.evaluation.native_workflow as native_workflow
from deepinvestigator.domain.models import MissionBudget
from deepinvestigator.evaluation.native_workflow import aggregate_metrics, normalize, score

REVISION = "bc6b94ae81cf5bfdb282547f577714c6b03c48ec"
PROTOCOL = "native-mission-eval-v2"
DATASET = "evals/datasets/mission_native_workflow_dev_v2.json"
DATASET_VERSION = "native-mission-dev-v2"
BASELINE = "mission_native_workflow_dev_v2_baseline.json"
METRICS = {
    "evidence_propagation": (20, 20),
    "evidence_provenance": (20, 20),
    "candidate_citation_resolution": (9, 12),
    "candidate_citation_coverage": (9, 10),
    "invalid_finding_rejection": (4, 4),
    "valid_finding_preservation": (6, 6),
    "accepted_citation_resolution": (7, 7),
    "accepted_citation_coverage": (6, 6),
    "structured_envelope_validity": (12, 13),
    "workflow_completion": (14, 14),
    "ordinary_completion": (10, 10),
    "controlled_outcome": (4, 4),
}


def _git(root: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "-c", "safe.directory=" + root.resolve().as_posix(), "-C", str(root), *args],
        check=True,
        capture_output=True,
    ).stdout


def _blob(root: Path, path: str) -> bytes:
    return _git(root, "show", f"{REVISION}:{path}")


def _revision_inputs(root: Path) -> list[str]:
    tracked = (
        _git(root, "ls-tree", "-r", "--name-only", REVISION, "src/deepinvestigator")
        .decode("utf-8")
        .splitlines()
    )
    return sorted(path for path in tracked if path.endswith(".py")) + [
        DATASET,
        "pyproject.toml",
        "uv.lock",
        "scripts/run_native_mission_workflow_evaluation.py",
        "tests/unit/test_native_workflow_evaluation.py",
        "tests/unit/test_grounding.py",
        "tests/unit/test_document_search_tool.py",
        "tests/unit/test_missions.py",
        "tests/unit/test_bedrock_provider.py",
        "tests/unit/test_ollama_provider.py",
    ]


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _verify_source(root: Path, provenance: dict[str, Any]) -> None:
    if provenance.get("base_revision") != REVISION or provenance.get("source_dirty") is not False:
        raise ValueError("Report does not identify the required clean evaluator revision")
    fingerprints = provenance.get("source_sha256")
    paths = _revision_inputs(root)
    if not isinstance(fingerprints, dict) or set(fingerprints) != set(paths):
        raise ValueError("Source fingerprint inventory is incomplete or unexpected")
    for path in paths:
        blob = _blob(root, path)
        # Git's text checkout may use CRLF; both byte forms normalize to the same committed blob.
        allowed = (
            {_digest(blob), _digest(blob.replace(b"\n", b"\r\n"))}
            if b"\r\n" not in blob
            else {_digest(blob)}
        )
        if fingerprints[path] not in allowed:
            raise ValueError("Source fingerprint does not match the evaluated revision")
    # The verifier uses local imports; do not silently use changed scoring dependencies.
    _git(root, "diff", "--quiet", REVISION, "--", *paths)
    # This process uses the working evaluator to re-score, so it too must match the commit.
    evaluator = "src/deepinvestigator/evaluation/native_workflow.py"
    if Path(native_workflow.__file__).resolve() != (root / evaluator).resolve():
        raise ValueError("Loaded evaluator does not belong to the requested repository")
    index_hash = _git(root, "hash-object", "--", evaluator).strip()
    revision_hash = _git(root, "rev-parse", f"{REVISION}:{evaluator}").strip()
    if index_hash != revision_hash:
        raise ValueError("Working evaluator differs from the evaluated revision")


def verify_reports(first: dict[str, Any], second: dict[str, Any], root: Path) -> dict[str, Any]:
    """Reject incompatible reports; independently re-score and aggregate observations."""
    try:
        if normalize(first) != normalize(second):
            raise ValueError("Normalized reports differ")
        _verify_source(root, first["provenance"])
        if first["protocol"] != PROTOCOL or first["dataset_version"] != DATASET_VERSION:
            raise ValueError("Unexpected protocol or dataset version")
        dataset_bytes = _blob(root, DATASET)
        if first["dataset_sha256"] != first["provenance"]["source_sha256"][DATASET]:
            raise ValueError("Dataset hash and source fingerprint differ")
        if first["dataset_sha256"] not in {
            _digest(dataset_bytes),
            _digest(dataset_bytes.replace(b"\n", b"\r\n")),
        }:
            raise ValueError("Dataset does not match the evaluated revision")
        dataset = json.loads(dataset_bytes)
        if dataset["version"] != DATASET_VERSION:
            raise ValueError("Unexpected committed dataset version")
        expected_config = {
            "provider": "scripted-offline-v1",
            "model": "mock-model",
            "retrieval": "hashing-dense-v1",
            "pypdf_version": version("pypdf"),
            "chunking": "word-window-v1",
            "chunk_words": 80,
            "embedding_dimensions": 256,
            "default_mission_budget": MissionBudget().model_dump(),
        }
        if first["configuration"] != expected_config:
            raise ValueError("Unexpected evaluation configuration")
        cases = dataset["cases"]
        if len(first["results"]) != len(cases) or len(second["results"]) != len(cases):
            raise ValueError("Incomplete evaluation cases")
        first_ids, second_ids = set(), set()
        for case, one, two in zip(cases, first["results"], second["results"], strict=True):
            if one["case"] != case | {"category": case["id"]}:
                raise ValueError("Case does not match the committed dataset")
            first_ids.add(UUID(one["observed"]["checkpoint"]["id"]))
            second_ids.add(UUID(two["observed"]["checkpoint"]["id"]))
            decision = score(case, one["observed"])
            if (
                any(one.get(key) != value for key, value in decision.items())
                or decision["status"] != "passed"
            ):
                raise ValueError("Case observation or scoring is incomplete or invalid")
        if len(first_ids) != len(cases) or len(second_ids) != len(cases) or first_ids & second_ids:
            raise ValueError("Reports do not contain independent mission executions")
        totals = aggregate_metrics(first["results"])
        if first["micro_metrics"] != totals or set(totals) != set(METRICS):
            raise ValueError("Aggregate metrics are incomplete or inconsistent")
        if any(
            (totals[key]["numerator"], totals[key]["denominator"]) != expected
            for key, expected in METRICS.items()
        ):
            raise ValueError("Observed metric counts differ from the approved evaluation")
        expected_counts = {
            scope: {
                status: sum(
                    item["status"] == status and item["case"]["scope"] == scope
                    for item in first["results"]
                )
                for status in ("passed", "failed", "blocked", "not_applicable")
            }
            for scope in ("ordinary", "fault_injection")
        }
        if first["counts_by_scope"] != expected_counts:
            raise ValueError("Scope counts are inconsistent")
        return first
    except (
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        subprocess.CalledProcessError,
    ) as error:
        raise ValueError("Malformed or unverifiable evaluation report") from error


def project(report: dict[str, Any]) -> dict[str, Any]:
    """Hash free text and identifiers; retain stable structural evidence and metrics."""

    def hashed(value: str | None) -> str | None:
        return None if value is None else _digest(value.encode("utf-8"))

    def findings(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "statement_sha256": hashed(item["statement"]),
                "kind_sha256": hashed(item["kind"]),
                "evidence_ids_sha256": [hashed(value) for value in item["evidence_ids"]],
                "confidence": item.get("confidence"),
            }
            for item in items
        ]

    def results(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        projected = []
        for item in items:
            passages = []
            for passage in item.get("output", {}).get("passages", []):
                if (
                    not isinstance(passage, dict)
                    or not {
                        "evidence_id",
                        "document_id",
                        "filename",
                        "page_number",
                        "content",
                        "score",
                    }
                    <= passage.keys()
                ):
                    passages.append({"malformed": True})
                    continue
                passages.append(
                    {
                        "evidence_id_sha256": hashed(passage["evidence_id"]),
                        "document_id_sha256": hashed(passage["document_id"]),
                        "filename_sha256": hashed(passage["filename"]),
                        "content_sha256": hashed(passage["content"]),
                        "source_reference_sha256": hashed(passage.get("source_reference")),
                        "page_number": passage["page_number"],
                        "score": passage["score"],
                    }
                )
            projected.append({"status": item["status"], "passages": passages})
        return projected

    items = []
    for result in report["results"]:
        observation = result["observed"]
        items.append(
            {
                "case": result["case"],
                "status": result["status"],
                "reason": result["reason"],
                "assertions": result["assertions"],
                "metrics": result["metrics"],
                "envelope_valid": result["envelope_valid"],
                "candidate_findings": findings(result["candidate_findings"]),
                "observation": {
                    "status": observation["status"],
                    "native_results_before_validation": results(
                        observation["native_results_before_validation"]
                    ),
                    "tool_results": results(observation["tool_results"]),
                    "evidence": [
                        {
                            "id_sha256": hashed(item["id"]),
                            "document_id_sha256": hashed(item.get("document_id")),
                            "filename_sha256": hashed(item.get("filename")),
                            "content_sha256": hashed(item["content"]),
                            "source_reference_sha256": hashed(item.get("source_reference")),
                            "page_number": item.get("page_number"),
                            "retrieval_score": item.get("retrieval_score"),
                        }
                        for item in observation["evidence"]
                    ],
                    "findings": findings(observation["findings"]),
                    "candidate_response_sha256": hashed(observation["candidate_response"]),
                    "tool_calls_used": observation["tool_calls_used"],
                },
            }
        )
    return {
        key: report[key]
        for key in (
            "protocol",
            "dataset_version",
            "dataset_sha256",
            "configuration",
            "provenance",
            "counts_by_scope",
            "micro_metrics",
        )
    } | {"results": items}


def _reject_aliases(path: Path) -> None:
    if ".." in path.parts:
        raise ValueError("Path traversal is forbidden")
    for part in (path, *path.parents):
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise ValueError("Linked paths are forbidden")


def publish(run_a: Path, run_b: Path, root: Path, *, approved: bool) -> Path:
    """Publish only at the fixed repository path after explicit operator approval."""
    if not approved:
        raise ValueError("Explicit publication approval is required")
    _reject_aliases(root)
    root = root.absolute()
    _reject_aliases(root)
    for path in (run_a, run_b):
        _reject_aliases(path)
        _reject_aliases(path.absolute())
        if (root / "data" / "processed").resolve() not in path.resolve().parents:
            raise ValueError("Reports must be under the ignored generated-artifact root")
    if os.path.samefile(run_a, run_b):
        raise ValueError("Two distinct report files are required")
    destination = root / "evals" / "reports" / BASELINE
    _reject_aliases(destination)
    if destination.exists():
        raise FileExistsError("Frozen baseline already exists")
    first, second = [json.loads(path.read_text(encoding="utf-8")) for path in (run_a, run_b)]
    payload = project(verify_reports(first, second, root))
    with destination.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-a", type=Path, required=True)
    parser.add_argument("--run-b", type=Path, required=True)
    parser.add_argument("--confirm-publication", action="store_true")
    args = parser.parse_args()
    print(publish(args.run_a, args.run_b, Path.cwd(), approved=args.confirm_publication))


if __name__ == "__main__":
    main()
