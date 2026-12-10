"""Independent metric oracle and output safety tests for the native protocol."""

from pathlib import Path

import pytest

from deepinvestigator.evaluation.native_workflow import (
    aggregate_metrics,
    eligible_native_batches,
    fraction,
    normalize,
    parse_candidates,
    run,
    score,
    write,
)


def test_zero_denominator_and_malformed_envelopes() -> None:
    assert fraction(0, 0)["value"] is None
    assert parse_candidates('{"findings": [') == (False, [])
    assert parse_candidates('{"findings": []}') == (True, [])
    assert (
        parse_candidates('{"findings": [{"statement": "x", "kind": "fact"}]}')[1][0]["evidence_ids"]
        == []
    )


def test_micro_aggregation_uses_counts_not_average() -> None:
    aggregate = aggregate_metrics(
        [
            {"metrics": {"m": fraction(1, 1)}},
            {"metrics": {"m": fraction(1, 3)}},
            {"metrics": {"m": fraction(0, 0)}},
            {"metrics": {}},
        ]
    )
    assert aggregate["m"] == fraction(2, 4)
    assert (
        parse_candidates('{"findings": [{"statement": "x", "kind": "fact", "unknown": true}]}')[0]
        is False
    )


def test_independent_candidate_and_accepted_metrics() -> None:
    import json

    passage = {
        "evidence_id": "id",
        "document_id": "doc",
        "filename": "manual.pdf",
        "page_number": 1,
        "content": "text",
        "source_reference": None,
        "score": 0.8,
    }
    evidence = {
        "id": "id",
        "document_id": "doc",
        "filename": "manual.pdf",
        "page_number": 1,
        "content": "text",
        "source_reference": None,
        "source": "manual.pdf",
        "retrieval_score": 0.8,
    }
    candidates = [
        {"statement": "valid", "kind": "fact", "evidence_ids": ["id", "id"]},
        {"statement": "bad", "kind": "fact", "evidence_ids": ["missing"]},
        {"statement": "empty", "kind": "fact", "evidence_ids": []},
    ]
    accepted = [{"statement": "valid", "kind": "fact", "evidence_ids": ["id"]}]
    case = {
        "scope": "ordinary",
        "expected": {
            "status": "completed",
            "tool_statuses": ["success"],
            "evidence": 1,
            "accepted": 1,
        },
    }
    raw_result = {
        "tool_name": "search_documents",
        "status": "success",
        "error": None,
        "output": {"passages": [passage, passage]},
    }
    result = {
        "status": "completed",
        "tool_results": [raw_result],
        "native_results_before_validation": [raw_result],
        "evidence": [evidence],
        "findings": accepted,
        "tool_calls_used": 1,
        "report": {"mission_id": "m1", "evidence": [evidence], "findings": accepted},
        "checkpoint": {
            "id": "m1",
            "status": "completed",
            "tool_results": [raw_result],
            "budget": {"tool_calls_used": 1, "max_tool_calls": 10},
            "evidence": [evidence],
            "findings": accepted,
        },
        "candidate_response": json.dumps({"findings": candidates}),
    }
    scored = score(case, result)
    assert scored["status"] == "passed"
    metrics = scored["metrics"]
    assert (
        metrics["evidence_propagation"]["numerator"],
        metrics["evidence_propagation"]["denominator"],
    ) == (1, 1)
    assert (
        metrics["candidate_citation_resolution"]["numerator"],
        metrics["candidate_citation_resolution"]["denominator"],
    ) == (2, 3)
    assert (
        metrics["candidate_citation_coverage"]["numerator"],
        metrics["candidate_citation_coverage"]["denominator"],
    ) == (2, 3)
    assert (
        metrics["invalid_finding_rejection"]["numerator"],
        metrics["invalid_finding_rejection"]["denominator"],
    ) == (2, 2)
    assert (
        metrics["valid_finding_preservation"]["numerator"],
        metrics["valid_finding_preservation"]["denominator"],
    ) == (1, 1)
    assert (
        metrics["accepted_citation_resolution"]["numerator"],
        metrics["accepted_citation_resolution"]["denominator"],
    ) == (1, 1)
    result["findings"] = candidates
    assert score(case, result)["status"] == "failed"
    assert score(case, {})["status"] == "blocked"


def test_malformed_output_is_not_equivalent_to_empty_findings() -> None:
    case = {
        "scope": "ordinary",
        "expected": {"status": "completed", "tool_statuses": [], "evidence": 0, "accepted": 0},
    }
    observation = {
        "status": "completed",
        "tool_results": [],
        "native_results_before_validation": [],
        "evidence": [],
        "findings": [],
        "tool_calls_used": 0,
        "report": {"mission_id": "m1", "evidence": [], "findings": []},
        "checkpoint": {
            "id": "m1",
            "status": "completed",
            "tool_results": [],
            "budget": {"tool_calls_used": 0, "max_tool_calls": 10},
            "evidence": [],
            "findings": [],
        },
        "candidate_response": '{"findings": [',
    }
    assert score(case, observation)["status"] == "failed"
    observation["candidate_response"] = '{"findings": []}'
    assert score(case, observation)["status"] == "passed"


def test_independent_atomic_eligibility() -> None:
    passage = {
        "evidence_id": "e1",
        "document_id": "doc",
        "filename": "m.pdf",
        "page_number": 1,
        "content": "original",
        "source_reference": None,
        "score": 0.8,
    }
    success = {
        "tool_name": "search_documents",
        "status": "success",
        "error": None,
        "output": {"passages": [passage]},
    }
    conflict = {
        "tool_name": "search_documents",
        "status": "success",
        "error": None,
        "output": {
            "passages": [{**passage, "evidence_id": "new"}, {**passage, "content": "conflict"}]
        },
    }
    eligible, expected = eligible_native_batches([success, conflict])
    assert set(eligible) == {"e1"}
    assert expected[1]["status"] == "failure" and expected[1]["output"] == {}
    score_changed = {**success, "output": {"passages": [{**passage, "score": 0.2}]}}
    eligible, expected = eligible_native_batches([success, score_changed])
    assert eligible["e1"]["score"] == 0.8 and expected[1]["status"] == "success"


def _good_observation() -> tuple[dict, dict]:
    import json

    passage = {
        "evidence_id": "e1",
        "document_id": "d1",
        "filename": "m.pdf",
        "page_number": 1,
        "content": "original",
        "source_reference": None,
        "score": 0.8,
    }
    evidence = {
        "id": "e1",
        "document_id": "d1",
        "filename": "m.pdf",
        "page_number": 1,
        "content": "original",
        "source_reference": None,
        "source": "m.pdf",
        "retrieval_score": 0.8,
    }
    valid = {"statement": "valid", "kind": "fact", "evidence_ids": ["e1"]}
    invalid = {"statement": "invalid", "kind": "fact", "evidence_ids": ["unknown"]}
    tool = {
        "tool_name": "search_documents",
        "status": "success",
        "error": None,
        "output": {"passages": [passage]},
    }
    case = {
        "scope": "ordinary",
        "expected": {
            "status": "completed",
            "tool_statuses": ["success"],
            "evidence": 1,
            "accepted": 1,
        },
    }
    observation = {
        "status": "completed",
        "tool_results": [tool],
        "native_results_before_validation": [tool],
        "evidence": [evidence],
        "findings": [valid],
        "tool_calls_used": 1,
        "candidate_response": json.dumps({"findings": [valid, invalid]}),
        "report": {"mission_id": "m1", "evidence": [evidence], "findings": [valid]},
        "checkpoint": {
            "id": "m1",
            "status": "completed",
            "budget": {"tool_calls_used": 1, "max_tool_calls": 10},
            "tool_results": [tool],
            "evidence": [evidence],
            "findings": [valid],
        },
    }
    return case, observation


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_evidence",
        "unexpected_evidence",
        "content",
        "metadata",
        "duplicate",
        "accepted_invalid",
        "rejected_valid",
        "substitution",
        "missing_candidate",
        "lifecycle",
        "report",
        "checkpoint",
        "budget",
    ],
)
def test_adversarial_observations_do_not_pass(mutation: str) -> None:
    from copy import deepcopy

    case, original = _good_observation()
    assert score(case, original)["status"] == "passed"
    value = deepcopy(original)
    if mutation == "missing_evidence":
        value["evidence"] = []
    elif mutation == "unexpected_evidence":
        value["evidence"][0]["id"] = "fabricated"
    elif mutation == "content":
        value["evidence"][0]["content"] = "modified"
    elif mutation == "metadata":
        value["evidence"][0]["page_number"] = 2
    elif mutation == "duplicate":
        value["evidence"].append(deepcopy(value["evidence"][0]))
    elif mutation == "accepted_invalid":
        value["findings"].append(
            {"statement": "invalid", "kind": "fact", "evidence_ids": ["unknown"]}
        )
    elif mutation == "rejected_valid":
        value["findings"] = []
    elif mutation == "substitution":
        value["findings"][0]["statement"] = "substituted"
    elif mutation == "missing_candidate":
        value["candidate_response"] = None
    elif mutation == "lifecycle":
        value["status"] = "failed"
    elif mutation == "report":
        value["report"]["mission_id"] = "wrong"
    elif mutation == "checkpoint":
        value["checkpoint"]["findings"] = []
    elif mutation == "budget":
        value["tool_calls_used"] = 0
        value["checkpoint"]["budget"]["tool_calls_used"] = 0
    outcome = score(case, value)
    assert outcome["status"] != "passed"
    if mutation == "missing_evidence":
        assert outcome["metrics"]["evidence_propagation"]["denominator"] == 1
        assert outcome["metrics"]["evidence_propagation"]["numerator"] == 0


def test_missing_malformed_candidate_is_not_a_valid_expected_malformed() -> None:
    case, observation = _good_observation()
    case["expected"]["envelope_valid"] = False
    observation["candidate_response"] = None
    assert score(case, observation)["status"] == "failed"


def test_missing_nested_observation_is_explicitly_blocked() -> None:
    case, observation = _good_observation()
    del observation["tool_results"][0]["status"]
    assert score(case, observation)["status"] == "blocked"


def test_incorrectly_rejected_native_batch_does_not_disappear_from_recall() -> None:
    case, observation = _good_observation()
    case["expected"].update({"tool_statuses": ["failure"], "evidence": 0, "accepted": 0})
    failure = {
        "tool_name": "search_documents",
        "status": "failure",
        "error": "Document evidence validation failed",
        "output": {},
    }
    observation["tool_results"] = [failure]
    observation["checkpoint"]["tool_results"] = [failure]
    observation["evidence"] = []
    observation["findings"] = []
    observation["candidate_response"] = '{"findings": []}'
    observation["report"]["evidence"] = []
    observation["report"]["findings"] = []
    observation["checkpoint"]["evidence"] = []
    observation["checkpoint"]["findings"] = []
    result = score(case, observation)
    assert result["status"] == "failed"
    assert result["metrics"]["evidence_propagation"]["numerator"] == 0
    assert result["metrics"]["evidence_propagation"]["denominator"] == 1


def test_output_refuses_unsafe_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError):
        write(tmp_path / "evals" / "reports", {"results": [], "micro_metrics": {}})
    with pytest.raises(ValueError):
        write(Path("data/processed/../processed/result"), {"results": [], "micro_metrics": {}})
    destination = tmp_path / "data" / "processed" / "run"
    payload = {"results": [], "micro_metrics": {}}
    write(destination, payload)
    before = (destination / "mission_workflow.json").read_bytes()
    with pytest.raises(FileExistsError):
        write(destination, payload)
    assert (destination / "mission_workflow.json").read_bytes() == before


def test_output_refuses_symlink_alias(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "data" / "processed"
    root.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (root / "alias").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlink creation unavailable")
    with pytest.raises(ValueError):
        write(root / "alias" / "run", {"results": [], "micro_metrics": {}})


def test_native_run_metrics_and_provenance_reproduce() -> None:
    from copy import deepcopy

    first, second = run(), run()
    assert normalize(first) == normalize(second)
    assert len(first["results"]) == 14
    for path in (
        "verdict",
        "evidence",
        "raw_retrieval",
        "candidate",
        "accepted",
        "metric",
        "dataset",
        "configuration",
        "case",
        "source",
    ):
        altered = deepcopy(first)
        if path == "verdict":
            altered["results"][0]["status"] = "failed"
        elif path == "evidence":
            altered["results"][0]["observed"]["evidence"][0]["content"] = "changed"
        elif path == "raw_retrieval":
            altered["results"][0]["observed"]["native_results_before_validation"][0]["output"][
                "passages"
            ][0]["evidence_id"] = "changed"
        elif path == "candidate":
            altered["results"][0]["candidate_findings"][0]["statement"] = "changed"
        elif path == "accepted":
            altered["results"][0]["observed"]["findings"][0]["statement"] = "changed"
        elif path == "metric":
            altered["micro_metrics"]["evidence_propagation"]["numerator"] = -1
        elif path == "dataset":
            altered["dataset_sha256"] = "changed"
        elif path == "configuration":
            altered["configuration"]["model"] = "changed"
        elif path == "case":
            altered["results"][0]["case"]["expected"]["status"] = "changed"
        else:
            altered["provenance"]["source_sha256"]["changed"] = "changed"
        assert normalize(first) != normalize(altered)
    assert (
        first["provenance"]["source_sha256"]["evals/datasets/mission_native_workflow_dev_v2.json"]
        == first["dataset_sha256"]
    )
    for metric, aggregate in first["micro_metrics"].items():
        assert aggregate["numerator"] == sum(
            item["metrics"][metric]["numerator"] for item in first["results"]
        )
        assert aggregate["denominator"] == sum(
            item["metrics"][metric]["denominator"] for item in first["results"]
        )
