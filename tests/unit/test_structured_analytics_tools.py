"""Offline native-tool contracts; no mission or LLM integration."""

import pytest

from deepinvestigator.datasets.analytics import FactoryAnalytics
from deepinvestigator.datasets.factory import generate
from deepinvestigator.domain.models import ToolResultStatus
from deepinvestigator.llm.models import ToolCall
from deepinvestigator.tools.registry import ToolRegistry
from deepinvestigator.tools.structured_analytics import CalculateStatisticsTool, QueryDatasetTool


@pytest.fixture(autouse=True)
def offline_manuals(tmp_path, monkeypatch):
    corpus = tmp_path / "data/corpus"
    corpus.mkdir(parents=True)
    for letter in "ABC":
        (corpus / f"manual_{letter}_rev2.pdf").write_bytes(f"simulated {letter}".encode())
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def tools(tmp_path):
    dataset = tmp_path / "factory"
    generate(dataset, readings_per_machine=60)
    analytics = FactoryAnalytics(dataset)
    return QueryDatasetTool(analytics), CalculateStatisticsTool(analytics), analytics


def test_schemas_and_isolated_registry(tools):
    records, stats, _ = tools
    registry = ToolRegistry([records, stats])
    assert [definition.name for definition in registry.definitions] == [
        "query_dataset",
        "calculate_statistics",
    ]
    for definition in registry.definitions:
        assert definition.parameters["type"] == "object"
        assert definition.parameters["additionalProperties"] is False
        assert definition.description
    result = registry.execute(
        ToolCall(id="one", name="query_dataset", arguments={"table": "machines", "limit": 2})
    )
    assert result.status is ToolResultStatus.SUCCESS
    assert len(result.output["rows"]) == 2
    assert result.output["total_count"] == 3


def test_independent_statistical_result_and_provenance(tools):
    _, stats, _ = tools
    result = stats.execute({"metric": "defect_rate", "filters": {"machine_id": "M-A-01"}})
    assert result.status is ToolResultStatus.SUCCESS
    item = result.output["results"][0]
    assert item["value"] == pytest.approx(1 / 12)
    assert item["provenance"]["numerator"] == 1
    assert item["provenance"]["denominator"] == 12
    assert item["provenance"]["source_table"] == "inspections"
    assert "population" in " ".join(item["provenance"]["limitations"])
    assert len(item["provenance"]["manifest_sha256"]) == 64
    assert item["provenance"]["record_ids"][0] == "I-A-000"


def test_empty_missing_grouping_and_time(tools):
    records, stats, _ = tools
    empty = stats.execute({"metric": "mean", "filters": {"machine_id": "M-X-01"}})
    assert empty.status is ToolResultStatus.SUCCESS
    assert empty.output["results"][0]["value"] is None
    missing = stats.execute({"metric": "missing_count", "filters": {"machine_id": "M-A-01"}})
    assert missing.output["results"][0]["value"] == 0  # first 60 minutes have no gaps
    grouped = stats.execute({"metric": "count", "group_by": "line_id"})
    assert [(r["group"], r["value"]) for r in grouped.output["results"]] == [
        ("L-A", 60),
        ("L-B", 60),
        ("L-C", 60),
    ]
    page = records.execute(
        {
            "table": "sensor_readings",
            "filters": {
                "machine_id": "M-A-01",
                "start_at": "2026-02-01T00:00:00Z",
                "end_at": "2026-02-01T00:02:00Z",
            },
            "limit": 1,
            "offset": 1,
        }
    )
    assert page.status is ToolResultStatus.SUCCESS
    assert page.output["total_count"] == 2
    assert page.output["rows"][0]["reading_id"] == "R-A-00001"
    assert page.output["provenance"]["record_count"] == 1


@pytest.mark.parametrize(
    "arguments",
    [
        {"table": "sensor_readings; DROP TABLE machines"},
        {"table": "sensor_readings", "limit": 501},
        {"table": "sensor_readings", "limit": "2"},
        {"table": "sensor_readings", "dataset": "../untrusted"},
        {"table": "sensor_readings", "filters": {"machine_id": "M-A-01", "sql": "DELETE"}},
        {"table": "sensor_readings", "filters": {"machine_id": "X" * 129}},
        {"table": "sensor_readings", "filters": {"start_at": "2026-02-01T00:00:00"}},
    ],
)
def test_record_input_rejected(tools, arguments):
    records, _, _ = tools
    result = records.execute(arguments)
    assert result.status is ToolResultStatus.FAILURE
    assert result.error == "Invalid tool arguments"
    assert result.output == {}


@pytest.mark.parametrize(
    "arguments",
    [
        {"metric": "eval(1+1)"},
        {"metric": "mean", "threshold": 80},
        {"metric": "violation_rate", "threshold": 80},
        {"metric": "count", "group_by": "file_path"},
        {"metric": "mean", "filters": {"machine_id": 1}},
        {"metric": "count", "sql": "SELECT *"},
    ],
)
def test_stat_input_rejected(tools, arguments):
    _, stats, _ = tools
    result = stats.execute(arguments)
    assert result.status is ToolResultStatus.FAILURE
    assert result.error == "Invalid tool arguments"
    assert result.output == {}


def test_unsupported_unit_mismatch_and_sanitized_failure(tools):
    records, stats, _ = tools
    unsupported = records.execute({"table": "machines", "filters": {"batch_id": "B-A-001"}})
    assert unsupported.status is ToolResultStatus.FAILURE
    assert unsupported.error == "Unsupported dataset query"
    mismatch = stats.execute(
        {
            "metric": "violation_count",
            "threshold": 80,
            "unit": "N",
            "filters": {"machine_id": "M-A-01"},
        }
    )
    assert mismatch.status is ToolResultStatus.FAILURE
    assert mismatch.error == "Unsupported statistical query"
    mixed = stats.execute({"metric": "mean"})
    assert mixed.status is ToolResultStatus.FAILURE
    assert mixed.output == {}

    class BrokenAnalytics:
        def records(self, request):
            raise RuntimeError("secret-internal-path")

    broken = QueryDatasetTool(BrokenAnalytics())  # type: ignore[arg-type]
    result = broken.execute({"table": "machines"})
    assert result.error == "Dataset query failed"
    assert "secret" not in str(result)


def test_read_only_and_bounded_provenance(tools):
    import sqlite3

    records, stats, analytics = tools
    with pytest.raises(sqlite3.DatabaseError):
        analytics._db.execute("DELETE FROM sensor_readings")
    page = records.execute({"table": "sensor_readings", "limit": 1})
    assert len(page.output["rows"]) == 1
    result = stats.execute({"metric": "count", "filters": {"machine_id": "M-A-01"}})
    provenance = result.output["results"][0]["provenance"]
    assert provenance["ids_truncated"] is True
    assert provenance["record_count"] == 60
    assert len(provenance["record_ids"]) == 50
    assert result == stats.execute({"metric": "count", "filters": {"machine_id": "M-A-01"}})
