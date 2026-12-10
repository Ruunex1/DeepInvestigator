"""Explicitly publish a sanitized, non-overwriting M5-R1 development baseline."""

import argparse
import json
from pathlib import Path
from typing import Any

from deepinvestigator.evaluation.mission_workflow import (
    _value,
    normalize_report,
    source_provenance,
)

DESTINATION = Path("evals/reports/mission_workflow_dev_v1_baseline.json")


def freeze(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    """Project synthetic observations, omitting raw missions and provider requests."""
    if normalize_report(first) != normalize_report(second):
        raise ValueError("normalized evaluation runs differ")
    if first["provenance"] != source_provenance():
        raise ValueError("source inputs changed since evaluation")
    results = []
    for result in first["results"]:
        case, observed = result["case"], result["observed"]
        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "scope": case["scope"],
                "status": result["status"],
                "reason": result["reason"],
                "checks": [
                    {"reference": check, "observed": _value(observed, check["path"])}
                    for check in case["checks"]
                ],
                "observation": {
                    key: observed[key]
                    for key in (
                        "available_tools",
                        "status",
                        "steps_used",
                        "tool_calls_used",
                        "tool_results",
                        "evidence",
                        "findings",
                        "summary",
                        "limitations",
                    )
                },
                "citation_metrics": result["citation_metrics"],
            }
        )
    return {
        key: first[key]
        for key in (
            "version",
            "dataset_version",
            "dataset_sha256",
            "split",
            "provenance",
            "configuration",
            "capabilities_observed",
            "counts",
            "citation_metrics_by_scope",
        )
    } | {
        "results": results,
        "normalization": "Raw mission UUID, creation timestamp and application elapsed time "
        "excluded; raw runs are ignored.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-a", type=Path, required=True)
    parser.add_argument("--run-b", type=Path, required=True)
    parser.add_argument("--publish", action="store_true", required=True)
    args = parser.parse_args()
    first, second = [
        json.loads(path.read_text(encoding="utf-8")) for path in (args.run_a, args.run_b)
    ]
    result = freeze(first, second)
    with DESTINATION.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(DESTINATION)


if __name__ == "__main__":
    main()
