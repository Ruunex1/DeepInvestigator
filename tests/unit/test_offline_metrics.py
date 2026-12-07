"""Independent examples for the offline structured-event summary."""

import json
import math
from pathlib import Path

import pytest

from deepinvestigator.offline_metrics import _category, _summary, _validate_number, aggregate


def test_finite_samples_never_produce_nonfinite_json():
    result = aggregate(
        [{"event": "http.request.completed", "status_code": 200, "duration_ms": 1e308}] * 2
    )
    json.dumps(result, allow_nan=False)


def test_synthetic_fixture_aggregates():
    path = Path("tests/fixtures/observability/synthetic_metrics.jsonl")
    # Keep the original 22-record regression population unchanged.
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()[:22]]
    result = aggregate(records)
    assert result["http"]["requests"] == 6
    assert result["http"]["confirmed_null_exceptions"] == 1
    assert result["http"]["error_rate"] == {"numerator": 2, "denominator": 4, "value": 0.5}
    assert result["mission"]["end_to_end_success_rate"]["numerator"] == 1
    assert result["mission"]["end_to_end_success_rate"]["denominator"] == 4
    assert result["llm"]["retry_attempts"] == 1
    assert result["llm"]["nonmock"]["input_tokens"]["sum"] == 0
    assert result["ingestion"]["reported_chunks"]["sum"] == 3
    assert result["citation"]["removal_ratio"]["value"] == 1 / 3
    assert aggregate(list(reversed(records))) == result


def test_expanded_synthetic_fixture_composition():
    path = Path("tests/fixtures/observability/synthetic_metrics.jsonl")
    records = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    assert len(records) == 50 and all(isinstance(record, dict) for record in records)
    from collections import Counter

    assert Counter(record["event"] for record in records) == {
        "http.request.completed": 10,
        "http.request.error": 2,
        "mission.completed": 8,
        "llm.completed": 7,
        "tool.completed": 5,
        "document.ingestion.completed": 5,
        "retrieval.completed": 5,
        "citation.verification.completed": 8,
    }
    assert all(record["timestamp"] == "2026-01-01T00:00:00+00:00" for record in records)
    assert all(
        record["fixture_case"].startswith("negative_")
        for record in records
        if "fixture_case" in record
    )


def test_empty_and_duplicate_records():
    empty = aggregate([])
    assert empty["http"]["requests"] == 0
    assert empty["http"]["error_rate"]["value"] is None
    item = {"event": "http.request.completed", "request_id": "same", "status_code": None}
    result = aggregate([item, item, {"event": "http.request.error", "request_id": "same"}])
    assert result["http"]["requests"] == 2
    assert result["http"]["confirmed_null_exceptions"] == 0


@pytest.mark.parametrize(
    "value,state",
    [
        (1, "valid"),
        (1.5, "valid"),
        (0, "valid"),
        (0.0, "valid"),
        (None, "missing"),
        (-1, "invalid"),
        ("1", "invalid"),
        (True, "invalid"),
        (False, "invalid"),
        ([], "invalid"),
        ({}, "invalid"),
        (math.nan, "invalid"),
        (math.inf, "invalid"),
        (-math.inf, "invalid"),
    ],
)
def test_duration_validation(value, state):
    assert _validate_number(value, "duration_ms")[0] == state


@pytest.mark.parametrize(
    "field,value,state",
    [
        ("input_tokens", 1, "valid"),
        ("input_tokens", 0, "valid"),
        ("input_tokens", 1.5, "invalid"),
        ("chunk_count", 0.0, "invalid"),
        ("status_code", 99, "invalid"),
        ("status_code", 600, "invalid"),
        ("status_code", 200, "valid"),
        ("attempt", 0, "invalid"),
        ("attempt", 1, "valid"),
        ("requested_top_k", 21, "invalid"),
    ],
)
def test_integer_field_domains(field, value, state):
    assert _validate_number(value, field)[0] == state


def test_numeric_summary_states_and_percentiles():
    rows = [
        {"duration_ms": 0},
        {"duration_ms": 10.0},
        {"duration_ms": 20},
        {},
        {"duration_ms": None},
        {"duration_ms": True},
        {"duration_ms": -1},
    ]
    result = _summary(rows, "duration_ms")
    assert (
        result["eligible_samples"],
        result["valid_samples"],
        result["missing_samples"],
        result["invalid_samples"],
    ) == (7, 3, 2, 2)
    assert result["sum"] == 30 and result["mean"] == 10
    assert result["p50"] == 10 and result["p95"] == 19
    assert result["coverage"] == {"numerator": 3, "denominator": 7, "value": 3 / 7}
    assert _summary(list(reversed(rows)), "duration_ms") == result
    for rows in ([], [{}], [{"duration_ms": None}], [{"duration_ms": -1}]):
        summary = _summary(rows, "duration_ms")
        assert summary["sum"] is summary["mean"] is summary["p50"] is summary["p95"] is None
    assert _summary([], "duration_ms")["coverage"]["value"] is None
    assert _summary([{"duration_ms": 0}], "duration_ms")["p95"] == 0
    assert _summary([{"duration_ms": 7}], "duration_ms")["p50"] == 7
    assert _summary([{"duration_ms": 2}, {"duration_ms": 2}], "duration_ms")["p95"] == 2


@pytest.mark.parametrize(
    "value,expected",
    [
        ("mock", "mock"),
        ("other", "other"),
        (None, "missing"),
        ("SYNTHETIC_SECRET", "unrecognized"),
        (True, "invalid_type"),
        (3, "invalid_type"),
        ([], "invalid_type"),
        ({}, "invalid_type"),
    ],
)
def test_category_is_bounded(value, expected):
    assert _category(value, frozenset({"mock", "bedrock"})) == expected


def test_aggregator_handles_unhashable_categories_without_exposing_values():
    rows = [
        {"event": "llm.completed", "provider": value, "status": value}
        for value in ("mock", "other", None, "SECRET_SENTINEL", True, 4, [], {})
    ]
    rows += [
        {"event": "mission.completed", "status": [], "persistence_status": {}},
        {"event": []},
        {"event": "tool.completed", "status": {}},
    ]
    result = aggregate(rows)
    assert result["llm"]["provider_categories"] == {
        "mock": 1,
        "other": 1,
        "missing": 1,
        "unrecognized": 1,
        "invalid_type": 4,
    }
    assert result["mission"]["statuses"]["invalid_type"] == 1
    assert "SECRET_SENTINEL" not in repr(result)


def test_http_statuses_and_conservative_correlation():
    base = {"service": "svc", "environment": "dev"}

    def completion(identifier, status=None, **extra):
        return {
            **base,
            "event": "http.request.completed",
            "request_id": identifier,
            "status_code": status,
            **extra,
        }

    def error(identifier, **extra):
        return {**base, "event": "http.request.error", "request_id": identifier, **extra}

    rows = [
        completion("a", 200, duration_ms=0),
        completion("b", 202),
        completion("c", 404),
        completion("d", 500),
        completion("lower", 100),
        completion("upper", 599),
        completion("match"),
        error("match"),
        completion("unmatched"),
        completion("duplicate"),
        completion("duplicate"),
        error("duplicate"),
        completion("double-error"),
        error("double-error"),
        error("double-error"),
        completion("cross"),
        error("cross", environment="other"),
        completion(None),
        completion("invalid id"),
        {**base, "event": "http.request.completed", "request_id": "missing"},
        completion("bad", True),
        completion("bad2", 99),
        error("orphan"),
        error("c"),
    ]
    result = aggregate(rows)["http"]
    assert result["requests"] == 17
    assert result["statuses"] == {
        "100": 1,
        "200": 1,
        "202": 1,
        "404": 1,
        "500": 1,
        "599": 1,
        "invalid": 2,
        "missing": 1,
    }
    assert result["status_classes"] == {"1xx": 1, "2xx": 2, "4xx": 1, "5xx": 2}
    assert result["numeric_error_count"] == 3
    assert result["error_rate"] == {"numerator": 3, "denominator": 6, "value": 0.5}
    assert (
        result["null_statuses"],
        result["confirmed_null_exceptions"],
        result["unmatched_null_statuses"],
        result["ambiguous_null_statuses"],
        result["missing_correlation_context"],
        result["invalid_correlation_context"],
    ) == (8, 1, 2, 3, 1, 1)
    assert result["observed_failure_rate"] == {"numerator": 4, "denominator": 17, "value": 4 / 17}
    assert result["duration_ms"]["valid_samples"] == 1 and result["duration_ms"]["mean"] == 0
    assert aggregate(list(reversed(rows)))["http"] == result


def test_http_streams_disambiguate_only_when_complete():
    base = {"service": "svc", "environment": "dev", "request_id": "same"}
    rows = [
        {**base, "event": "http.request.completed", "status_code": None, "@logStream": "one"},
        {**base, "event": "http.request.completed", "status_code": None, "@logStream": "two"},
        {**base, "event": "http.request.error", "@logStream": "one"},
    ]
    result = aggregate(rows)["http"]
    assert result["confirmed_null_exceptions"] == 1 and result["unmatched_null_statuses"] == 1
    rows[-1].pop("@logStream")
    assert aggregate(rows)["http"]["ambiguous_null_statuses"] == 2


def test_mission_domain_persistence_and_end_to_end_denominators():
    scenarios = [
        ("completed", "success", 0),
        ("completed", "failure", 10),
        ("failed", "success", None),
        ("failed", "failure", 20),
        ("budget_exhausted", "success", None),
        ("completed", None, None),
        ("cancelled", "success", None),
        ("unknown_secret", "success", None),
        ("completed", [], None),
    ]
    rows = [
        {
            "event": "mission.completed",
            "status": status,
            "persistence_status": persistence,
            "duration_ms": duration,
        }
        for status, persistence, duration in scenarios
    ]
    result = aggregate(rows)["mission"]
    assert result["investigation_success_rate"] == {"numerator": 4, "denominator": 8, "value": 0.5}
    assert (
        result["failure_rate"]["numerator"] == 2 and result["cancellation_rate"]["numerator"] == 1
    )
    assert result["persistence_success_rate"] == {"numerator": 5, "denominator": 7, "value": 5 / 7}
    assert result["persistence_coverage"] == {"numerator": 7, "denominator": 9, "value": 7 / 9}
    assert result["end_to_end_success_rate"] == {"numerator": 1, "denominator": 6, "value": 1 / 6}
    assert result["excluded_domain"] == 1 and result["excluded_end_to_end"] == 3
    assert result["persistence"]["missing"] == 1 and result["persistence"]["invalid_type"] == 1
    assert result["duration_ms"]["valid_samples"] == 3 and result["duration_ms"]["mean"] == 10
    assert "unknown_secret" not in repr(result)
    assert aggregate(list(reversed(rows)))["mission"] == result


def test_empty_http_and_mission_denominators():
    result = aggregate([])
    assert result["http"]["null_status_rate"]["value"] is None
    assert result["mission"]["investigation_success_rate"]["value"] is None
    assert result["mission"]["persistence_coverage"]["value"] is None
    assert result["mission"]["end_to_end_coverage"]["value"] is None


def test_unexpected_mission_failure_status_is_an_emitted_terminal_value():
    result = aggregate(
        [{"event": "mission.completed", "status": "failure", "persistence_status": "success"}]
    )["mission"]
    assert result["failure_rate"] == {"numerator": 1, "denominator": 1, "value": 1.0}


def test_provider_attempt_metrics_independent_counts_and_coverage():
    rows = [
        {
            "event": "llm.completed",
            "provider": "mock",
            "status": "success",
            "attempt": 1,
            "input_tokens": None,
            "request_duration_ms": 1,
        },
        {
            "event": "llm.completed",
            "provider": "BedrockProvider",
            "status": "failure",
            "attempt": 1,
            "request_duration_ms": 2,
        },
        {
            "event": "llm.completed",
            "provider": "bedrock",
            "status": "success",
            "attempt": 2,
            "input_tokens": 0,
            "output_tokens": 4,
            "total_tokens": 4,
            "inference_duration_ms": 0,
            "request_duration_ms": 3,
        },
        {
            "event": "llm.completed",
            "provider": "bedrock",
            "status": "success",
            "attempt": 3,
            "input_tokens": 5,
            "output_tokens": 2,
            "total_tokens": 8,
            "inference_duration_ms": None,
        },
        {
            "event": "llm.completed",
            "provider": "ollama",
            "status": "success",
            "attempt": 1,
            "input_tokens": True,
            "output_tokens": 0,
            "total_tokens": 0,
            "inference_duration_ms": -1,
        },
        {
            "event": "llm.completed",
            "provider": "other",
            "status": "unknown",
            "attempt": 0,
            "input_tokens": 999,
        },
        {"event": "llm.completed", "provider": None, "status": None},
        {"event": "llm.completed", "provider": [], "status": {}},
        {"event": "llm.completed", "provider": "SENSITIVE_PROVIDER", "status": "SENSITIVE_STATUS"},
        {
            "event": "mission.completed",
            "status": "budget_exhausted",
            "persistence_status": "success",
        },
    ]
    result = aggregate(rows)["llm"]
    assert result["count"] == 9 and result["success_count"] == 4 and result["failure_count"] == 1
    assert result["success_rate"] == {"numerator": 4, "denominator": 5, "value": 0.8}
    assert result["excluded_outcomes"] == 4 and result["retry_attempts"] == 2
    assert result["attempt_number"]["valid_samples"] == 5
    assert result["provider_categories"] == {
        "bedrock": 3,
        "ollama": 1,
        "mock": 1,
        "other": 1,
        "missing": 1,
        "invalid_type": 1,
        "unrecognized": 1,
    }
    assert result["by_provider"]["bedrock"]["count"] == 3
    assert result["nonmock"]["input_tokens"]["sum"] == 5
    assert result["nonmock"]["input_tokens"]["valid_samples"] == 2
    assert result["nonmock"]["input_tokens"]["invalid_samples"] == 1
    assert result["nonmock"]["output_tokens"]["valid_samples"] == 3
    assert result["nonmock"]["inference_duration_ms"]["sum"] == 0
    assert result["token_total_consistency"] == {
        "eligible": 4,
        "complete_samples": 2,
        "inconsistent": 1,
        "incomplete_or_invalid": 2,
    }
    assert "SENSITIVE_" not in repr(result)
    assert aggregate(list(reversed(rows)))["llm"] == result
    duplicate = aggregate([rows[2], rows[2]])["llm"]
    assert duplicate["count"] == 2 and duplicate["retry_attempts"] == 2


def test_tool_metrics_bounded_categories_and_zero_duration():
    values = [
        ("echo_objective", "success", 0),
        ("analyze_image", "failure", 4),
        ("other", "success", None),
        (None, None, -1),
        ([], {}, "1"),
        ("SENSITIVE_TOOL", "unknown", 2),
    ]
    rows = [
        {"event": "tool.completed", "tool_name": name, "status": status, "duration_ms": duration}
        for name, status, duration in values
    ]
    result = aggregate(rows)["tool"]
    assert result["count"] == 6 and result["success_count"] == 2 and result["failure_count"] == 1
    assert result["failure_rate"] == {"numerator": 1, "denominator": 3, "value": 1 / 3}
    assert result["excluded_outcomes"] == 3
    assert result["tool_categories"] == {
        "echo_objective": 1,
        "analyze_image": 1,
        "other": 1,
        "missing": 1,
        "invalid_type": 1,
        "unrecognized": 1,
    }
    assert result["duration_ms"]["valid_samples"] == 3 and result["duration_ms"]["mean"] == 2
    assert result["by_tool"]["echo_objective"]["duration_ms"]["sum"] == 0
    assert "SENSITIVE_TOOL" not in repr(result)
    assert aggregate(list(reversed(rows)))["tool"] == result
    empty = aggregate([])
    assert empty["llm"]["success_rate"]["value"] is None
    assert empty["tool"]["failure_rate"]["value"] is None
    assert empty["llm"]["nonmock"]["total_tokens"]["sum"] is None


def test_ingestion_coverage_backend_and_repeated_reported_chunks():
    rows = [
        {"status": "success", "storage_backend": "upload", "chunk_count": 3, "duration_ms": 0},
        {"status": "success", "storage_backend": "upload", "chunk_count": 3, "duration_ms": 2},
        {"status": "success", "storage_backend": "other", "chunk_count": 0},
        {"status": "success", "storage_backend": None},
        {"status": "success", "storage_backend": [], "chunk_count": True, "duration_ms": -1},
        {"status": "failure", "storage_backend": "SENSITIVE_BACKEND"},
        {"status": "unknown", "storage_backend": "S3DocumentStorage"},
    ]
    records = [{"event": "document.ingestion.completed", **row} for row in rows]
    result = aggregate(records)["ingestion"]
    assert result["count"] == 7 and result["success_count"] == 5 and result["failure_count"] == 1
    assert result["failure_rate"] == {"numerator": 1, "denominator": 6, "value": 1 / 6}
    assert result["reported_chunks"]["sum"] == 6
    assert (
        result["reported_chunks"]["eligible_samples"],
        result["reported_chunks"]["valid_samples"],
        result["reported_chunks"]["missing_samples"],
        result["reported_chunks"]["invalid_samples"],
    ) == (5, 3, 1, 1)
    assert result["storage_backends"] == {
        "upload": 2,
        "other": 1,
        "missing": 1,
        "invalid_type": 1,
        "unrecognized": 1,
        "S3DocumentStorage": 1,
    }
    assert "SENSITIVE_BACKEND" not in repr(result)
    assert aggregate(list(reversed(records)))["ingestion"] == result
    assert aggregate([])["ingestion"]["failure_rate"]["value"] is None


def test_retrieval_zero_results_and_inconsistency():
    rows = [
        {
            "status": "success",
            "strategy": "hashing-dense-v1",
            "requested_top_k": 2,
            "retrieved_count": 1,
            "duration_ms": 0,
        },
        {"status": "success", "strategy": "other", "requested_top_k": 5, "retrieved_count": 0},
        {"status": "success", "strategy": [], "requested_top_k": 1},
        {
            "status": "success",
            "strategy": "unknown-secret",
            "requested_top_k": 2,
            "retrieved_count": 3,
        },
        {"status": "success", "retrieved_count": True, "requested_top_k": 0, "duration_ms": -1},
        {"status": "failure", "requested_top_k": 3},
        {"status": "unknown", "requested_top_k": None},
    ]
    records = [{"event": "retrieval.completed", **row} for row in rows]
    result = aggregate(records)["retrieval"]
    assert (result["success_count"], result["failure_count"], result["excluded_outcomes"]) == (
        5,
        1,
        1,
    )
    assert result["zero_result_rate"] == {"numerator": 1, "denominator": 3, "value": 1 / 3}
    assert result["returned_count"]["sum"] == 4 and result["returned_exceeds_top_k"] == 1
    assert (
        result["returned_count"]["eligible_samples"],
        result["returned_count"]["missing_samples"],
        result["returned_count"]["invalid_samples"],
    ) == (5, 1, 1)
    assert result["strategies"]["missing"] == 3 and result["strategies"]["unrecognized"] == 1
    assert "unknown-secret" not in repr(result)
    assert aggregate(list(reversed(records)))["retrieval"] == result
    assert aggregate([])["retrieval"]["zero_result_rate"]["value"] is None


def test_citation_ratio_uses_same_consistent_pairs():
    rows = [
        {"findings_checked": 10, "findings_retained": 8, "findings_removed": 2},
        {"findings_checked": 20},
        {"findings_removed": 3},
        {"findings_checked": 0, "findings_retained": 0, "findings_removed": 0},
        {"findings_checked": 1, "findings_removed": 2},
        {"findings_checked": 3, "findings_retained": 4, "findings_removed": 0},
        {"findings_checked": 10, "findings_retained": 5, "findings_removed": 2},
        {"findings_checked": 2, "findings_removed": 1},
        {"findings_checked": True, "findings_removed": 0},
        {"findings_checked": 1.0, "findings_removed": 0},
        {"findings_checked": -1, "findings_removed": 0},
        {},
    ]
    records = [
        {"event": "citation.verification.completed", "status": "success", **row} for row in rows
    ]
    first = aggregate(records[:3])["citation"]
    assert first["removal_ratio"] == {"numerator": 2, "denominator": 10, "value": 0.2}
    result = aggregate(records)["citation"]
    assert (
        result["paired_samples"],
        result["missing_or_invalid_pairs"],
        result["inconsistent_pairs"],
    ) == (3, 6, 3)
    assert result["removal_ratio"] == {"numerator": 3, "denominator": 12, "value": 0.25}
    assert result["removal_ratio"]["value"] != (0.2 + 0.5) / 2
    assert result["paired_coverage"] == {"numerator": 3, "denominator": 12, "value": 0.25}
    assert result["observed_removed"]["sum"] == 10
    assert aggregate(list(reversed(records)))["citation"] == result
    zero = aggregate([records[3]])["citation"]
    assert zero["paired_samples"] == 1 and zero["removal_ratio"]["value"] is None
    duplicate = aggregate([records[0], records[0]])["citation"]
    assert duplicate["removal_ratio"] == {"numerator": 4, "denominator": 20, "value": 0.2}
    assert aggregate([])["citation"]["removal_ratio"]["value"] is None
