"""Read-only, bounded analytics over validated fictional factory records."""

import csv
import hashlib
import json
import sqlite3
import statistics
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from deepinvestigator.datasets.factory import TABLES, validate

Table = Literal[
    "production_lines",
    "machines",
    "batches",
    "sensor_readings",
    "inspections",
    "maintenance_events",
    "incidents",
    "documents",
]
Metric = Literal[
    "count",
    "min",
    "max",
    "mean",
    "median",
    "pstdev",
    "missing_count",
    "valid_count",
    "defect_rate",
    "violation_count",
    "violation_rate",
]
Group = Literal["machine_id", "line_id", "sensor_type"]
TIME_COLUMN = {
    "batches": "started_at",
    "sensor_readings": "timestamp",
    "inspections": "inspected_at",
    "maintenance_events": "opened_at",
    "incidents": "start_at",
    "documents": "effective_from",
}
ID_COLUMN = {name: model.id_field for name, model in TABLES.items()}
SCHEMA = """
CREATE TABLE production_lines(
 line_id TEXT PRIMARY KEY, name TEXT NOT NULL, product_type TEXT NOT NULL);
CREATE TABLE machines(
 machine_id TEXT PRIMARY KEY, line_id TEXT NOT NULL REFERENCES production_lines(line_id),
 model TEXT NOT NULL, installed_at TEXT NOT NULL);
CREATE TABLE batches(
 batch_id TEXT PRIMARY KEY, machine_id TEXT NOT NULL REFERENCES machines(machine_id),
 started_at TEXT NOT NULL, ended_at TEXT NOT NULL, units_produced INTEGER NOT NULL
 CHECK(units_produced>0), units_rejected INTEGER NOT NULL
 CHECK(units_rejected>=0 AND units_rejected<=units_produced), CHECK(started_at<ended_at));
CREATE TABLE sensor_readings(
 reading_id TEXT PRIMARY KEY, machine_id TEXT NOT NULL REFERENCES machines(machine_id),
 timestamp TEXT NOT NULL, sensor_type TEXT NOT NULL, value REAL, unit TEXT NOT NULL,
 quality_flag TEXT NOT NULL CHECK(quality_flag IN ('valid','missing')),
 CHECK((value IS NULL AND quality_flag='missing') OR
       (value IS NOT NULL AND value>=0 AND quality_flag='valid')));
CREATE TABLE inspections(
 inspection_id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES batches(batch_id),
 inspected_at TEXT NOT NULL, asset_id TEXT,
 observed_status TEXT NOT NULL CHECK(observed_status IN ('pass','defect','uncertain')));
CREATE TABLE maintenance_events(
 event_id TEXT PRIMARY KEY, machine_id TEXT NOT NULL REFERENCES machines(machine_id),
 opened_at TEXT NOT NULL, closed_at TEXT NOT NULL, action TEXT NOT NULL,
 status TEXT NOT NULL, description TEXT NOT NULL, CHECK(opened_at<closed_at));
CREATE TABLE incidents(
 incident_id TEXT PRIMARY KEY, machine_id TEXT NOT NULL REFERENCES machines(machine_id),
 start_at TEXT NOT NULL, end_at TEXT NOT NULL, summary TEXT NOT NULL,
 status TEXT NOT NULL, CHECK(start_at<end_at));
CREATE TABLE documents(
 document_id TEXT PRIMARY KEY, revision TEXT NOT NULL, effective_from TEXT NOT NULL,
 effective_to TEXT, machine_id TEXT REFERENCES machines(machine_id),
 path TEXT NOT NULL, sha256 TEXT NOT NULL);
CREATE INDEX readings_machine_time ON sensor_readings(machine_id,timestamp);
CREATE INDEX batches_machine_time ON batches(machine_id,started_at);
CREATE INDEX inspections_batch_time ON inspections(batch_id,inspected_at);
"""


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    machine_id: str | None = Field(default=None, max_length=128)
    line_id: str | None = Field(default=None, max_length=128)
    batch_id: str | None = Field(default=None, max_length=128)
    sensor_type: str | None = Field(default=None, max_length=64)
    start_at: datetime | None = None
    end_at: datetime | None = None

    @model_validator(mode="after")
    def valid(self) -> "Filters":
        for value in (self.start_at, self.end_at):
            if value is not None and (value.tzinfo is None or value.utcoffset() != timedelta(0)):
                raise ValueError("time filters must be UTC")
        if self.start_at and self.end_at and self.start_at >= self.end_at:
            raise ValueError("time range must be nonempty")
        return self


class RecordQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table: Table
    filters: Filters = Field(default_factory=Filters)
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0, le=100000)


class AnalysisQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: Metric = Field(
        description=(
            "Count is total rows, including missing readings; valid_count counts non-null "
            "readings. Unit and threshold are only valid for violation_count/violation_rate."
        )
    )
    filters: Filters = Field(default_factory=Filters)
    group_by: Group | None = None
    threshold: float | None = None
    unit: Literal["degC", "N", "kN"] | None = Field(
        default=None,
        description=(
            "Required for violation_count/violation_rate; omit for count and all other metrics."
        ),
    )
    direction: Literal["above", "below"] = "above"

    @model_validator(mode="after")
    def valid(self) -> "AnalysisQuery":
        import math

        if self.threshold is not None and not math.isfinite(self.threshold):
            raise ValueError("threshold must be finite")
        if self.metric in ("violation_count", "violation_rate") and self.threshold is None:
            raise ValueError("violation metric requires threshold")
        if self.metric in ("violation_count", "violation_rate") and self.unit is None:
            raise ValueError("violation metric requires unit")
        if self.metric not in ("violation_count", "violation_rate") and self.threshold is not None:
            raise ValueError("threshold only applies to violations")
        if self.metric not in ("violation_count", "violation_rate") and self.unit is not None:
            raise ValueError("unit only applies to violations")
        return self


class Provenance(BaseModel):
    dataset_version: str
    manifest_sha256: str
    source_table: str
    filters: Filters
    calculation: str
    unit: str | None
    numerator: int | None
    denominator: int | None
    record_count: int
    record_ids: list[str]
    record_ids_sha256: str
    ids_truncated: bool
    missing_handling: str
    limitations: list[str]


class AnalysisResult(BaseModel):
    group: str | None
    value: float | int | None
    valid_count: int
    missing_count: int
    provenance: Provenance


class RecordResult(BaseModel):
    rows: list[dict[str, object]]
    total_count: int
    provenance: Provenance


def _time(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


class FactoryAnalytics:
    """Only typed, allowlisted queries; no arbitrary SQL or path accepted from requests."""

    def __init__(self, dataset: Path):
        manifest = validate(dataset)
        self.dataset_version = str(manifest["dataset_version"])
        self.manifest_sha256 = hashlib.sha256((dataset / "manifest.json").read_bytes()).hexdigest()
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            db.executescript(SCHEMA)
            with db:
                for table, model in TABLES.items():
                    with (dataset / f"{table}.csv").open(encoding="utf-8", newline="") as stream:
                        records = list(csv.DictReader(stream))
                    columns = list(model.model_fields)
                    placeholders = ",".join("?" for _ in columns)
                    sql = f"INSERT INTO {table} ({','.join(columns)}) VALUES ({placeholders})"
                    db.executemany(
                        sql,
                        [
                            [None if record[c] == "" else record[c] for c in columns]
                            for record in records
                        ],
                    )
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("SQLite foreign key check failed")
            db.execute("PRAGMA query_only=ON")
            db.set_authorizer(
                lambda action, *_: (
                    sqlite3.SQLITE_OK
                    if action
                    in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION)
                    else sqlite3.SQLITE_DENY
                )
            )
        except Exception:
            db.close()
            raise
        self._db = db
        self._lock = Lock()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _select(self, table: Table, filters: Filters) -> list[sqlite3.Row]:
        clauses: list[str] = []
        params: list[str] = []
        joins = ""
        if table == "inspections":
            joins = (
                " JOIN batches b ON t.batch_id=b.batch_id"
                " JOIN machines m ON b.machine_id=m.machine_id"
            )
            machine_expr, line_expr = "b.machine_id", "m.line_id"
        elif table == "production_lines":
            machine_expr, line_expr = None, "t.line_id"
        elif table == "machines":
            machine_expr, line_expr = "t.machine_id", "t.line_id"
        else:
            joins = " JOIN machines m ON t.machine_id=m.machine_id"
            machine_expr, line_expr = "t.machine_id", "m.line_id"
        for value, expression in (
            (filters.machine_id, machine_expr),
            (filters.line_id, line_expr),
            (filters.batch_id, "t.batch_id" if table in ("batches", "inspections") else None),
            (filters.sensor_type, "t.sensor_type" if table == "sensor_readings" else None),
        ):
            if value is not None:
                if expression is None:
                    raise ValueError("filter unsupported for table")
                clauses.append(f"{expression}=?")
                params.append(value)
        time_col = TIME_COLUMN.get(table)
        for time_value, operator in ((filters.start_at, ">="), (filters.end_at, "<")):
            if time_value is not None:
                if time_col is None:
                    raise ValueError("time filter unsupported for table")
                clauses.append(f"t.{time_col}{operator}?")
                params.append(_time(time_value))
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        machine_select = f", {machine_expr} AS _machine_id" if machine_expr else ""
        sql = (
            f"SELECT t.*, {line_expr} AS _line_id{machine_select} "
            f"FROM {table} t{joins}{where} ORDER BY t.{ID_COLUMN[table]}"
        )
        with self._lock:
            return list(self._db.execute(sql, params))

    def _provenance(
        self,
        table: Table,
        filters: Filters,
        calculation: str,
        rows: list[sqlite3.Row],
        unit: str | None = None,
        numerator: int | None = None,
        denominator: int | None = None,
        limitations: list[str] | None = None,
    ) -> Provenance:
        ids = sorted(str(row[ID_COLUMN[table]]) for row in rows)
        digest = hashlib.sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest()
        return Provenance(
            dataset_version=self.dataset_version,
            manifest_sha256=self.manifest_sha256,
            source_table=table,
            filters=filters,
            calculation=calculation,
            unit=unit,
            numerator=numerator,
            denominator=denominator,
            record_count=len(ids),
            record_ids=ids[:50],
            record_ids_sha256=digest,
            ids_truncated=len(ids) > 50,
            missing_handling=(
                "null sensor values excluded from numeric calculations; counted separately"
            ),
            limitations=limitations or ["Fictional observations do not establish causality."],
        )

    def records(self, request: RecordQuery) -> RecordResult:
        rows = self._select(request.table, request.filters)
        selected = rows[request.offset : request.offset + request.limit]
        result = [{k: row[k] for k in row.keys() if not k.startswith("_")} for row in selected]
        return RecordResult(
            rows=result,
            total_count=len(rows),
            provenance=self._provenance(
                request.table,
                request.filters,
                f"ordered primary key; offset={request.offset}; limit={request.limit}",
                selected,
                limitations=[
                    "Page provenance covers returned rows only; total_count covers all matches."
                ],
            ),
        )

    def analyze(self, request: AnalysisQuery) -> list[AnalysisResult]:
        table: Table = "inspections" if request.metric == "defect_rate" else "sensor_readings"
        if table == "inspections" and request.filters.sensor_type is not None:
            raise ValueError("sensor filter unsupported for defect rate")
        if table == "sensor_readings" and request.filters.batch_id is not None:
            raise ValueError("batch filter unsupported for sensor metrics")
        if request.group_by == "sensor_type" and table != "sensor_readings":
            raise ValueError("sensor grouping unsupported for inspections")
        rows = self._select(table, request.filters)
        groups: dict[str | None, list[sqlite3.Row]] = {}
        if request.group_by:
            for row in rows:
                key = (
                    row["_line_id"]
                    if request.group_by == "line_id"
                    else row["_machine_id"]
                    if request.group_by == "machine_id"
                    else row["sensor_type"]
                )
                groups.setdefault(str(key), []).append(row)
        else:
            groups[None] = rows
        results = []
        for key, group in sorted(groups.items(), key=lambda item: item[0] or ""):
            values = (
                [float(row["value"]) for row in group if row["value"] is not None]
                if table == "sensor_readings"
                else []
            )
            missing = len(group) - len(values) if table == "sensor_readings" else 0
            units = {row["unit"] for row in group} if table == "sensor_readings" else set()
            if request.metric not in ("count", "missing_count", "valid_count") and len(units) > 1:
                raise ValueError("incompatible measurement units; filter/group by sensor")
            if request.unit is not None and units and units != {request.unit}:
                raise ValueError("threshold unit does not match measurements")
            numerator = denominator = None
            if request.metric == "count":
                value: float | int | None = len(group)
            elif request.metric == "missing_count":
                value = missing
            elif request.metric == "valid_count":
                value = len(values)
            elif request.metric == "min":
                value = min(values) if values else None
            elif request.metric == "max":
                value = max(values) if values else None
            elif request.metric == "mean":
                value = statistics.mean(values) if values else None
            elif request.metric == "median":
                value = statistics.median(values) if values else None
            elif request.metric == "pstdev":
                value = statistics.pstdev(values) if values else None
            elif request.metric == "defect_rate":
                numerator = sum(row["observed_status"] == "defect" for row in group)
                denominator = len(group)
                value = numerator / denominator if denominator else None
            else:
                assert request.threshold is not None
                numerator = sum(
                    v > request.threshold if request.direction == "above" else v < request.threshold
                    for v in values
                )
                denominator = len(values)
                value = (
                    numerator
                    if request.metric == "violation_count"
                    else numerator / denominator
                    if denominator
                    else None
                )
            unit = (
                "fraction"
                if request.metric.endswith("rate")
                else next(iter(units))
                if units and request.metric in ("min", "max", "mean", "median", "pstdev")
                else "count"
            )
            limits = ["Fictional observations do not establish causality."]
            if request.metric == "defect_rate":
                limits.append(
                    "Sampled inspections, not population batch rejects; "
                    "small denominators are unstable."
                )
            results.append(
                AnalysisResult(
                    group=key,
                    value=value,
                    valid_count=len(values) if table == "sensor_readings" else len(group),
                    missing_count=missing,
                    provenance=self._provenance(
                        table,
                        request.filters,
                        (
                            f"{request.metric}; group_by={request.group_by}; "
                            f"threshold={request.threshold} {request.unit}; "
                            f"direction={request.direction}; "
                            "strict comparison; half-open UTC interval"
                        ),
                        group,
                        unit,
                        numerator,
                        denominator,
                        limits,
                    ),
                )
            )
        return results
