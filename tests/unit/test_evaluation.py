from __future__ import annotations

from pathlib import Path

import pytest

from deepinvestigator.evaluation.runner import (  # noqa: I001
    EvaluationError,
    load_cases,
    run_baselines,
    write_report,
)

DATASET = Path("evals/datasets/missions_v1.jsonl")


def test_versioned_reference_set_has_dev_and_heldout_coverage() -> None:
    cases = load_cases(DATASET)

    assert len(cases) == 24
    assert {case.split for case in cases} == {"development", "heldout"}
    assert {"missing_evidence", "tool_failure", "prompt_injection"} <= {
        case.category for case in cases
    }


def test_comparative_runs_preserve_metric_denominators(tmp_path: Path) -> None:
    runs = run_baselines(load_cases(DATASET), split="heldout")
    output = tmp_path / "report.json"
    write_report(output, runs, split="heldout")

    assert [run.metrics.baseline for run in runs] == [
        "llm_only_mock",
        "retrieval_only",
        "single_agent_retrieval",
        "agent_with_citation_verification",
    ]
    assert runs[0].metrics.tool_calls == 0
    assert runs[1].metrics.tool_calls == 8
    assert runs[2].metrics.citation_correctness is not None
    assert runs[2].metrics.latency_p95_ms >= runs[2].metrics.latency_p50_ms
    assert output.is_file()


def test_evaluation_set_rejects_duplicate_ids(tmp_path: Path) -> None:
    duplicate = tmp_path / "duplicate.jsonl"
    line = DATASET.read_text(encoding="utf-8").splitlines()[0]
    duplicate.write_text((line + "\n") * 20, encoding="utf-8")

    with pytest.raises(EvaluationError, match="uniquely identified"):
        load_cases(duplicate)
