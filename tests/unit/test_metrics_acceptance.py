"""Integrated checks against independently hand-counted synthetic expectations."""

import json
from pathlib import Path

import pytest

from deepinvestigator.offline_metrics import aggregate

ROOT = Path("tests/fixtures/observability")


def _records():
    return [
        json.loads(line)
        for line in (ROOT / "synthetic_metrics.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _compare(actual, expected):
    if isinstance(expected, dict):
        for key, value in expected.items():
            assert key in actual
            _compare(actual[key], value)
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, rel=1e-12, abs=1e-12)
    else:
        assert actual == expected


def test_full_fixture_matches_hand_counted_expectations():
    records = _records()
    expected = json.loads((ROOT / "expected_metrics.json").read_text(encoding="utf-8"))
    actual = aggregate(records)
    _compare(actual, expected)
    assert aggregate(list(reversed(records))) == actual
    json.dumps(actual, allow_nan=False)


def test_family_independence_and_duplicate_records():
    records = _records()
    before = aggregate(records)
    after = aggregate(records + [records[0]])
    assert after["http"]["requests"] == before["http"]["requests"] + 1
    for family in ("mission", "llm", "tool", "ingestion", "retrieval", "citation"):
        assert after[family] == before[family]


def test_empty_malformed_and_strict_json():
    result = aggregate(
        [
            None,
            42,
            {"event": "arbitrary_secret"},
            {"event": []},
            {
                "event": "tool.completed",
                "tool_name": "SYNTHETIC_SECRET",
                "status": {},
                "duration_ms": float("nan"),
            },
        ]
    )
    assert result["malformed_records"] == 2 and result["unknown_events"] == 2
    assert result["tool"]["duration_ms"]["sum"] is None
    assert "SYNTHETIC_SECRET" not in json.dumps(result, allow_nan=False)
    assert aggregate([])["http"]["error_rate"]["value"] is None


def test_null_only_and_invalid_only_measurements_are_not_zero():
    rows = [
        {
            "event": "llm.completed",
            "provider": "bedrock",
            "status": "success",
            "input_tokens": None,
            "output_tokens": True,
        },
        {
            "event": "llm.completed",
            "provider": "ollama",
            "status": "success",
            "input_tokens": None,
            "output_tokens": -1,
        },
    ]
    result = aggregate(rows)["llm"]["nonmock"]
    assert result["input_tokens"]["missing_samples"] == 2
    assert result["output_tokens"]["invalid_samples"] == 2
    assert result["input_tokens"]["sum"] is None and result["output_tokens"]["sum"] is None
    json.dumps(result, allow_nan=False)
