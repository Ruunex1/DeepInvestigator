"""Deterministic offline summaries of observed structured event records.

Records are counted as supplied: no event ID exists, so duplicates are not removed.
Percentiles use linear interpolation at position (n - 1) * p.
Empty samples yield null; one sample yields that value; repeated values retain
their multiplicity. This does not claim CloudWatch percentile parity. Numeric
coverage uses valid samples divided by the caller-supplied eligible records.
Reported ingestion chunks are not unique chunks. Retrieval counts exceeding
top-k remain in observed summaries and are separately flagged. Citation pairs
with missing retained counts remain eligible; invalid retained or inconsistent
complete counters are excluded. Ratios use sums from the same eligible pairs.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

_INTEGER_FIELDS = {
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "chunk_count",
    "requested_top_k",
    "retrieved_count",
    "findings_checked",
    "findings_retained",
    "findings_removed",
    "status_code",
    "attempt",
    "steps_used",
    "tool_calls",
    "retry_count",
    "token_usage",
    "evidence_count",
    "findings_count",
}


def _validate_number(value: object, field: str) -> tuple[str, int | float | None]:
    """Classify a measurement without coercing types or missing values."""
    if value is None:
        return "missing", None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "invalid", None
    if field in _INTEGER_FIELDS and not isinstance(value, int):
        return "invalid", None
    try:
        if not math.isfinite(value) or value < 0:
            return "invalid", None
    except OverflowError:
        return "invalid", None
    if field == "status_code" and not 100 <= value <= 599:
        return "invalid", None
    if field == "attempt" and value < 1:
        return "invalid", None
    if field == "requested_top_k" and not 1 <= value <= 20:
        return "invalid", None
    return "valid", value


def _number(value: object) -> float | None:
    state, result = _validate_number(value, "duration_ms")
    return float(result) if state == "valid" and result is not None else None


def _category(value: object, recognized: frozenset[str]) -> str:
    """Use bounded diagnostics, retaining explicit other and missing."""
    if value is None:
        return "missing"
    if not isinstance(value, str):
        return "invalid_type"
    if value == "other":
        return "other"
    return value if value in recognized else "unrecognized"


def _summary(records: Sequence[Mapping[str, Any]], field: str) -> dict[str, Any]:
    classified = [_validate_number(r.get(field), field) for r in records]
    values = sorted(v for state, v in classified if state == "valid" and v is not None)

    def percentile(p: float) -> float | None:
        if not values:
            return None
        position = (len(values) - 1) * p
        low = int(position)
        high = min(low + 1, len(values) - 1)
        return values[low] + (values[high] - values[low]) * (position - low)

    total = sum(values) if values else None
    sum_overflow = False
    if isinstance(total, float) and not math.isfinite(total):
        total = None
        sum_overflow = True
    mean = sum(value / len(values) for value in values) if values else None
    if mean is not None and not math.isfinite(mean):
        mean = None
    return {
        "samples": len(values),
        "eligible_samples": len(records),
        "valid_samples": len(values),
        "missing_samples": sum(state == "missing" for state, _ in classified),
        "invalid_samples": sum(state == "invalid" for state, _ in classified),
        "coverage": _rate(len(values), len(records)),
        "missing_or_invalid": len(records) - len(values),
        "sum": total,
        "sum_overflow": sum_overflow,
        "mean": mean,
        "p50": percentile(0.5),
        "p95": percentile(0.95),
    }


def _rate(numerator: int, denominator: int) -> dict[str, Any]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
    }


def _provider_category(value: object) -> str:
    """Normalize only historic provider-class labels emitted by this project."""
    aliases = {"MockLLMProvider": "mock", "BedrockProvider": "bedrock", "OllamaProvider": "ollama"}
    if isinstance(value, str):
        value = aliases.get(value, value)
    return _category(value, frozenset({"mock", "bedrock", "ollama"}))


def _outcomes(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    categories = Counter(
        _category(r.get("status"), frozenset({"success", "failure"})) for r in records
    )
    success, failure = categories["success"], categories["failure"]
    denominator = success + failure
    return {
        "statuses": dict(sorted(categories.items())),
        "success_count": success,
        "failure_count": failure,
        "excluded_outcomes": len(records) - denominator,
        "success_rate": _rate(success, denominator),
        "failure_rate": _rate(failure, denominator),
    }


def _group_summary(
    records: Sequence[Mapping[str, Any]],
    field: str,
    categories: frozenset[str],
    duration_field: str,
) -> dict[str, Any]:
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for record in records:
        key = (
            _provider_category(record.get(field))
            if field == "provider"
            else _category(record.get(field), categories)
        )
        groups.setdefault(key, []).append(record)
    return {
        key: {
            "count": len(group),
            **_outcomes(group),
            "duration_ms": _summary(group, duration_field),
        }
        for key, group in sorted(groups.items())
    }


def _correlation_key(record: Mapping[str, Any]) -> tuple[str, str, str] | None:
    """Require valid request ID and nonempty matching service/environment."""
    request, service, environment = (
        record.get(k) for k in ("request_id", "service", "environment")
    )
    if not isinstance(request, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", request) is None:
        return None
    if not all(isinstance(v, str) and v for v in (service, environment)):
        return None
    assert isinstance(service, str) and isinstance(environment, str)
    return service, environment, request


def _http_correlation(
    http: Sequence[Mapping[str, Any]], errors: Sequence[Mapping[str, Any]]
) -> dict[str, int]:
    """Only one-to-one dataset matches qualify; a stream must match if supplied.

    Unique matches within this dataset do not establish global request identity.
    """
    outcomes = Counter(
        {"confirmed": 0, "unmatched": 0, "ambiguous": 0, "missing_context": 0, "invalid_context": 0}
    )
    for record in http:
        if "status_code" not in record or record["status_code"] is not None:
            continue
        key = _correlation_key(record)
        if key is None:
            if any(
                record.get(k) is None or record.get(k) == ""
                for k in ("request_id", "service", "environment")
            ):
                outcomes["missing_context"] += 1
            else:
                outcomes["invalid_context"] += 1
            continue
        completions = [item for item in http if _correlation_key(item) == key]
        matching_errors = [item for item in errors if _correlation_key(item) == key]
        # If every candidate has a valid stream, disambiguate by stream. Otherwise
        # treat any multiplicity or inconsistent stream metadata as ambiguous.
        candidates = completions + matching_errors
        if candidates and all(
            isinstance(item.get("@logStream"), str) and item.get("@logStream")
            for item in candidates
        ):
            completions = [
                item for item in completions if item["@logStream"] == record["@logStream"]
            ]
            matching_errors = [
                item for item in matching_errors if item["@logStream"] == record["@logStream"]
            ]
        elif any("@logStream" in item for item in candidates):
            outcomes["ambiguous"] += 1
            continue
        if len(completions) != 1 or len(matching_errors) > 1:
            outcomes["ambiguous"] += 1
        elif len(matching_errors) == 1:
            outcomes["confirmed"] += 1
        else:
            outcomes["unmatched"] += 1
    return dict(outcomes)


def aggregate(records: Sequence[object]) -> dict[str, Any]:
    """Summarize observed records; unknown/malformed records remain visible."""
    valid = [r for r in records if isinstance(r, Mapping)]
    families = {
        name: [r for r in valid if r.get("event") == name]
        for name in (
            "http.request.completed",
            "http.request.error",
            "mission.completed",
            "llm.completed",
            "tool.completed",
            "document.ingestion.completed",
            "retrieval.completed",
            "citation.verification.completed",
        )
    }
    http = families["http.request.completed"]
    errors = families["http.request.error"]
    status_counts: Counter[str] = Counter()
    nulls = []
    known_statuses = []
    for r in http:
        s = r.get("status_code", "missing")
        if "status_code" not in r:
            status_counts["missing"] += 1
        elif s is None:
            nulls.append(r)
        elif _validate_number(s, "status_code")[0] == "valid":
            status_counts[str(s)] += 1
            known_statuses.append(s)
        else:
            status_counts["invalid"] += 1
    correlation = _http_correlation(http, errors)
    confirmed = correlation["confirmed"]
    bad = sum(400 <= s <= 599 for s in known_statuses)
    result: dict[str, Any] = {
        "records": len(records),
        "malformed_records": len(records) - len(valid),
        "unknown_events": sum(
            not isinstance(r.get("event"), str) or r.get("event") not in families for r in valid
        ),
        "duplicate_policy": "count all supplied records",
        "http": {
            "requests": len(http),
            "statuses": dict(sorted(status_counts.items())),
            "status_classes": dict(
                sorted(Counter(f"{s // 100}xx" for s in known_statuses).items())
            ),
            "numeric_error_count": bad,
            "missing_status_count": status_counts["missing"],
            "invalid_status_count": status_counts["invalid"],
            "error_rate": _rate(bad, len(known_statuses)),
            "null_statuses": len(nulls),
            "null_status_rate": _rate(len(nulls), len(http)),
            "confirmed_null_exceptions": confirmed,
            "unmatched_null_statuses": correlation["unmatched"],
            "ambiguous_null_statuses": correlation["ambiguous"],
            "missing_correlation_context": correlation["missing_context"],
            "invalid_correlation_context": correlation["invalid_context"],
            "observed_failure_rate": _rate(bad + confirmed, len(http)),
            "duration_ms": _summary(http, "duration_ms"),
        },
    }
    mission = families["mission.completed"]
    domain = Counter(
        _category(
            r.get("status"),
            frozenset({"completed", "failed", "failure", "cancelled", "budget_exhausted"}),
        )
        for r in mission
    )
    persistence = Counter(
        _category(r.get("persistence_status"), frozenset({"success", "failure"})) for r in mission
    )
    eligible = [
        r
        for r in mission
        if _category(
            r.get("status"),
            frozenset({"completed", "failed", "failure", "cancelled", "budget_exhausted"}),
        )
        in {"completed", "failed", "failure", "cancelled", "budget_exhausted"}
        and _category(r.get("persistence_status"), frozenset({"success", "failure"}))
        in {"success", "failure"}
    ]
    terminal = sum(
        domain[k] for k in ("completed", "failed", "failure", "cancelled", "budget_exhausted")
    )
    result["mission"] = {
        "count": len(mission),
        "statuses": dict(sorted(domain.items())),
        "investigation_success_rate": _rate(domain["completed"], terminal),
        "failure_rate": _rate(domain["failed"] + domain["failure"], terminal),
        "budget_exhaustion_rate": _rate(domain["budget_exhausted"], terminal),
        "cancellation_rate": _rate(domain["cancelled"], terminal),
        "excluded_domain": len(mission) - terminal,
        "persistence": dict(sorted(persistence.items())),
        "persistence_success_rate": _rate(
            persistence["success"], persistence["success"] + persistence["failure"]
        ),
        "persistence_coverage": _rate(
            persistence["success"] + persistence["failure"], len(mission)
        ),
        "end_to_end_success_rate": _rate(
            sum(
                r.get("status") == "completed" and r.get("persistence_status") == "success"
                for r in eligible
            ),
            len(eligible),
        ),
        "excluded_end_to_end": len(mission) - len(eligible),
        "end_to_end_coverage": _rate(len(eligible), len(mission)),
        "duration_ms": _summary(mission, "duration_ms"),
    }
    llm = families["llm.completed"]
    nonmock = [r for r in llm if _provider_category(r.get("provider")) in {"bedrock", "ollama"}]
    token_fields = ("input_tokens", "output_tokens", "total_tokens")
    complete_token_records = [
        r
        for r in nonmock
        if all(_validate_number(r.get(field), field)[0] == "valid" for field in token_fields)
    ]
    result["llm"] = {
        "count": len(llm),
        **_outcomes(llm),
        "provider_categories": dict(
            sorted(Counter(_provider_category(r.get("provider")) for r in llm).items())
        ),
        "status_categories": dict(
            sorted(
                Counter(
                    _category(r.get("status"), frozenset({"success", "failure"})) for r in llm
                ).items()
            )
        ),
        "unknown_or_other_provider": sum(
            _provider_category(r.get("provider")) not in {"mock", "bedrock", "ollama"} for r in llm
        ),
        "by_provider": _group_summary(llm, "provider", frozenset(), "request_duration_ms"),
        "retry_attempts": sum(
            _validate_number(r.get("attempt"), "attempt")[0] == "valid" and r["attempt"] > 1
            for r in llm
        ),
        "request_duration_ms": _summary(llm, "request_duration_ms"),
        "attempt_number": _summary(llm, "attempt"),
        "token_total_consistency": {
            "eligible": len(nonmock),
            "complete_samples": len(complete_token_records),
            "inconsistent": sum(
                r["input_tokens"] + r["output_tokens"] != r["total_tokens"]
                for r in complete_token_records
            ),
            "incomplete_or_invalid": len(nonmock) - len(complete_token_records),
        },
        "nonmock": {
            field: _summary(nonmock, field)
            for field in ("inference_duration_ms", "input_tokens", "output_tokens", "total_tokens")
        },
    }
    for key, name in (
        ("tool", "tool.completed"),
        ("ingestion", "document.ingestion.completed"),
        ("retrieval", "retrieval.completed"),
    ):
        group = families[name]
        result[key] = {
            "count": len(group),
            "statuses": dict(
                sorted(
                    Counter(
                        _category(r.get("status"), frozenset({"success", "failure"})) for r in group
                    ).items()
                )
            ),
            "failure_rate": _rate(
                sum(r.get("status") == "failure" for r in group),
                sum(
                    _category(r.get("status"), frozenset({"success", "failure"}))
                    in {"success", "failure"}
                    for r in group
                ),
            ),
            "duration_ms": _summary(group, "duration_ms"),
        }
    tool = families["tool.completed"]
    result["tool"].update(_outcomes(tool))
    result["tool"]["tool_categories"] = dict(
        sorted(
            Counter(
                _category(r.get("tool_name"), frozenset({"echo_objective", "analyze_image"}))
                for r in tool
            ).items()
        )
    )
    result["tool"]["by_tool"] = _group_summary(
        tool, "tool_name", frozenset({"echo_objective", "analyze_image"}), "duration_ms"
    )
    ingestion = families["document.ingestion.completed"]
    result["ingestion"].update(_outcomes(ingestion))
    backends = frozenset({"upload", "LocalDocumentStorage", "S3DocumentStorage"})
    result["ingestion"]["storage_backends"] = dict(
        sorted(Counter(_category(r.get("storage_backend"), backends) for r in ingestion).items())
    )
    result["ingestion"]["by_backend"] = _group_summary(
        ingestion, "storage_backend", backends, "duration_ms"
    )
    result["ingestion"]["reported_chunks"] = _summary(
        [r for r in families["document.ingestion.completed"] if r.get("status") == "success"],
        "chunk_count",
    )
    result["retrieval"]["requested_top_k"] = _summary(
        families["retrieval.completed"], "requested_top_k"
    )
    result["retrieval"]["returned_count"] = _summary(
        [r for r in families["retrieval.completed"] if r.get("status") == "success"],
        "retrieved_count",
    )
    retrieval = families["retrieval.completed"]
    result["retrieval"].update(_outcomes(retrieval))
    result["retrieval"]["strategies"] = dict(
        sorted(
            Counter(
                _category(r.get("strategy"), frozenset({"hashing-dense-v1"})) for r in retrieval
            ).items()
        )
    )
    successes = [r for r in retrieval if r.get("status") == "success"]
    valid_returned = [
        r
        for r in successes
        if _validate_number(r.get("retrieved_count"), "retrieved_count")[0] == "valid"
    ]
    result["retrieval"]["zero_results"] = sum(r["retrieved_count"] == 0 for r in valid_returned)
    result["retrieval"]["zero_result_rate"] = _rate(
        result["retrieval"]["zero_results"], len(valid_returned)
    )
    result["retrieval"]["returned_exceeds_top_k"] = sum(
        _validate_number(r.get("requested_top_k"), "requested_top_k")[0] == "valid"
        and r["retrieved_count"] > r["requested_top_k"]
        for r in valid_returned
    )
    citations = families["citation.verification.completed"]
    eligible_citations = [r for r in citations if r.get("status") == "success"]
    pairs: list[tuple[int, int]] = []
    incomplete = inconsistent = 0
    for r in eligible_citations:
        checked_state, checked = _validate_number(r.get("findings_checked"), "findings_checked")
        removed_state, removed = _validate_number(r.get("findings_removed"), "findings_removed")
        retained_state, retained = _validate_number(r.get("findings_retained"), "findings_retained")
        if checked_state != "valid" or removed_state != "valid" or retained_state == "invalid":
            incomplete += 1
            continue
        assert isinstance(checked, int) and isinstance(removed, int)
        if removed > checked or (
            retained is not None and (retained > checked or retained + removed != checked)
        ):
            inconsistent += 1
            continue
        pairs.append((checked, removed))
    result["citation"] = {
        "count": len(citations),
        **_outcomes(citations),
        "duration_ms": _summary(citations, "duration_ms"),
        "observed_checked": _summary(eligible_citations, "findings_checked"),
        "observed_retained": _summary(eligible_citations, "findings_retained"),
        "observed_removed": _summary(eligible_citations, "findings_removed"),
        "paired_samples": len(pairs),
        "excluded_pairs": len(eligible_citations) - len(pairs),
        "missing_or_invalid_pairs": incomplete,
        "inconsistent_pairs": inconsistent,
        "paired_coverage": _rate(len(pairs), len(eligible_citations)),
        "checked": sum(a for a, _ in pairs) if pairs else None,
        "removed": sum(b for _, b in pairs) if pairs else None,
        "removal_ratio": _rate(int(sum(b for _, b in pairs)), int(sum(a for a, _ in pairs)))
        if pairs
        else _rate(0, 0),
        "retained": _summary(eligible_citations, "findings_retained"),
    }
    return result
