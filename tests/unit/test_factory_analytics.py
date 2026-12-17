import csv
import hashlib
import sqlite3
import statistics
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from deepinvestigator.datasets.analytics import (
    AnalysisQuery,
    FactoryAnalytics,
    Filters,
    RecordQuery,
)
from deepinvestigator.datasets.factory import generate


@pytest.fixture(autouse=True)
def offline_manuals(tmp_path, monkeypatch):
    corpus = tmp_path / "data/corpus"
    corpus.mkdir(parents=True)
    for letter in "ABC":
        (corpus / f"manual_{letter}_rev2.pdf").write_bytes(f"simulated {letter}".encode())
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def sample(tmp_path):
    output = tmp_path / "factory"
    generate(output, readings_per_machine=60)
    return output, FactoryAnalytics(output)


def test_independent_csv_statistics(sample):
    output, service = sample
    with (output / "sensor_readings.csv").open(newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["machine_id"] == "M-A-01"]
    values = [float(r["value"]) for r in rows if r["value"]]
    filters = Filters(machine_id="M-A-01")
    expected = {
        "count": len(rows),
        "valid_count": len(values),
        "missing_count": len(rows) - len(values),
        "min": min(values),
        "max": max(values),
        "mean": statistics.mean(values),
        "median": statistics.median(values),
        "pstdev": statistics.pstdev(values),
    }
    for metric, reference in expected.items():
        result = service.analyze(AnalysisQuery(metric=metric, filters=filters))[0]
        assert result.value == pytest.approx(reference)
        assert result.provenance.record_count == len(rows)
        assert (
            result.provenance.manifest_sha256
            == hashlib.sha256((output / "manifest.json").read_bytes()).hexdigest()
        )


def test_grouping_threshold_and_mixed_units(sample):
    _, service = sample
    result = service.analyze(
        AnalysisQuery(
            metric="violation_count",
            threshold=80,
            unit="degC",
            filters=Filters(machine_id="M-A-01"),
        )
    )[0]
    assert result.value == 0  # smoke profile ends before injected excursions
    grouped = service.analyze(AnalysisQuery(metric="count", group_by="line_id"))
    assert [(r.group, r.value) for r in grouped] == [("L-A", 60), ("L-B", 60), ("L-C", 60)]
    with pytest.raises(ValueError, match="incompatible"):
        service.analyze(AnalysisQuery(metric="mean"))
    with pytest.raises(ValueError, match="unit does not match"):
        service.analyze(
            AnalysisQuery(
                metric="violation_rate",
                threshold=80,
                unit="N",
                filters=Filters(machine_id="M-A-01"),
            )
        )


def test_time_boundaries_empty_and_pagination(sample):
    _, service = sample
    begin = datetime(2026, 2, 1, tzinfo=UTC)
    filt = Filters(machine_id="M-A-01", start_at=begin, end_at=begin + timedelta(minutes=1))
    page = service.records(RecordQuery(table="sensor_readings", filters=filt, limit=1))
    assert page.total_count == 1 and page.rows[0]["reading_id"] == "R-A-00000"
    page2 = service.records(RecordQuery(table="sensor_readings", filters=filt, offset=1))
    assert page2.rows == [] and page2.total_count == 1
    empty = service.analyze(AnalysisQuery(metric="mean", filters=Filters(machine_id="M-X-01")))[0]
    assert empty.value is None and empty.valid_count == 0
    with pytest.raises(ValidationError):
        Filters(start_at=begin.replace(tzinfo=None))


def test_defect_rate_and_small_denominator(sample):
    _, service = sample
    result = service.analyze(AnalysisQuery(metric="defect_rate", group_by="machine_id"))
    assert [(r.group, r.value) for r in result] == [
        ("M-A-01", pytest.approx(1 / 12)),
        ("M-B-01", pytest.approx(1 / 12)),
        ("M-C-01", pytest.approx(1 / 12)),
    ]
    one = service.analyze(AnalysisQuery(metric="defect_rate", filters=Filters(batch_id="B-A-001")))[
        0
    ]
    assert one.value == 1 and one.provenance.denominator == 1


def test_validation_injection_and_read_only(sample):
    _, service = sample
    with pytest.raises(ValidationError):
        RecordQuery(table="sensor_readings; DROP TABLE machines")
    with pytest.raises(ValidationError):
        RecordQuery(table="sensor_readings", limit=501)
    with pytest.raises(ValueError, match="unsupported"):
        service.records(RecordQuery(table="machines", filters=Filters(batch_id="x")))
    with pytest.raises(sqlite3.DatabaseError):
        service._db.execute("DELETE FROM machines")
    with pytest.raises(sqlite3.DatabaseError):
        service._db.execute("ATTACH ':memory:' AS other")


def test_tampering_blocks_ingestion(sample):
    output, _ = sample
    path = output / "sensor_readings.csv"
    path.write_bytes(path.read_bytes() + b"bad\n")
    with pytest.raises(ValueError, match="hash mismatch"):
        FactoryAnalytics(output)


def test_provenance_bounded_and_stable(sample):
    _, service = sample
    query = AnalysisQuery(metric="count", filters=Filters(machine_id="M-A-01"))
    first = service.analyze(query)[0].model_dump()
    assert first == service.analyze(query)[0].model_dump()
    provenance = first["provenance"]
    assert provenance["ids_truncated"] is True
    assert len(provenance["record_ids"]) == 50
    assert provenance["record_count"] == 60
    assert len(provenance["record_ids_sha256"]) == 64


def test_threshold_equality_and_invalid_schema(tmp_path):
    import json

    output = tmp_path / "factory"
    generate(output, readings_per_machine=60)
    path = output / "sensor_readings.csv"
    lines = path.read_text().splitlines()
    fields = lines[1].split(",")
    fields[4] = "80.0"
    lines[1] = ",".join(fields)
    path.write_text("\n".join(lines) + "\n")
    manifest_path = output / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["tables"]["sensor_readings"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    service = FactoryAnalytics(output)
    exact = service.analyze(
        AnalysisQuery(
            metric="violation_count",
            threshold=80,
            unit="degC",
            filters=Filters(machine_id="M-A-01"),
        )
    )[0]
    assert exact.value == 0
    path.write_text(path.read_text().replace("reading_id", "bad_column", 1))
    manifest["tables"]["sensor_readings"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="columns mismatch"):
        FactoryAnalytics(output)
