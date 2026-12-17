"""Deterministic, fictional factory tables and independent integrity checks."""

import csv
import hashlib
import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import ClassVar, Literal, cast

from pydantic import BaseModel, ConfigDict, model_validator

VERSION = "factory-operational-v1"
START = datetime(2026, 2, 1, tzinfo=UTC)
LIMITS = {
    "M-A-01": ("forming_temperature", "degC", 70.0, 80.0, 85.0),
    "M-B-01": ("cable_tension", "N", 18.0, 24.0, 30.0),
    "M-C-01": ("press_force", "kN", 12.0, 16.0, 20.0),
}


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id_field: ClassVar[str]


class Line(Row):
    id_field = "line_id"
    line_id: str
    name: str
    product_type: str


class Machine(Row):
    id_field = "machine_id"
    machine_id: str
    line_id: str
    model: str
    installed_at: datetime


class Batch(Row):
    id_field = "batch_id"
    batch_id: str
    machine_id: str
    started_at: datetime
    ended_at: datetime
    units_produced: int
    units_rejected: int

    @model_validator(mode="after")
    def valid(self) -> "Batch":
        if (
            self.started_at >= self.ended_at
            or not 0 <= self.units_rejected <= self.units_produced
            or self.units_produced == 0
        ):
            raise ValueError("invalid batch interval or counts")
        return self


class Reading(Row):
    id_field = "reading_id"
    reading_id: str
    machine_id: str
    timestamp: datetime
    sensor_type: str
    value: float | None
    unit: str
    quality_flag: Literal["valid", "missing"]

    @model_validator(mode="after")
    def valid(self) -> "Reading":
        import math

        if (self.value is None) != (self.quality_flag == "missing"):
            raise ValueError("missing value/flag mismatch")
        if self.value is not None and (not math.isfinite(self.value) or self.value < 0):
            raise ValueError("invalid numeric value")
        return self


class Inspection(Row):
    id_field = "inspection_id"
    inspection_id: str
    batch_id: str
    inspected_at: datetime
    asset_id: str | None
    observed_status: Literal["pass", "defect", "uncertain"]


class Maintenance(Row):
    id_field = "event_id"
    event_id: str
    machine_id: str
    opened_at: datetime
    closed_at: datetime
    action: str
    status: Literal["closed"]
    description: str


class Incident(Row):
    id_field = "incident_id"
    incident_id: str
    machine_id: str
    start_at: datetime
    end_at: datetime
    summary: str
    status: Literal["open", "closed"]


class Document(Row):
    id_field = "document_id"
    document_id: str
    revision: str
    effective_from: datetime
    effective_to: datetime | None
    machine_id: str | None
    path: str
    sha256: str


TABLES: dict[str, type[Row]] = {
    "production_lines": Line,
    "machines": Machine,
    "batches": Batch,
    "sensor_readings": Reading,
    "inspections": Inspection,
    "maintenance_events": Maintenance,
    "incidents": Incident,
    "documents": Document,
}


def _stamp(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _csv_bytes(rows: list[Row], model: type[Row]) -> bytes:
    import io

    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(model.model_fields), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                key: _stamp(value)
                if isinstance(value, datetime)
                else ""
                if value is None
                else value
                for key, value in row.model_dump().items()
            }
        )
    return stream.getvalue().encode("utf-8")


def generate(output: Path, seed: int = 42, readings_per_machine: int = 3000) -> dict[str, object]:
    """Create an entirely new directory; never replace any existing content."""
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    if readings_per_machine < 60 or readings_per_machine > 10000:
        raise ValueError("readings_per_machine must be 60..10000")
    rng = random.Random(seed)
    rows: dict[str, list[Row]] = {name: [] for name in TABLES}
    specs = [
        ("A", "bottle", "DI-BTL-100"),
        ("B", "cable", "DI-CBL-200"),
        ("C", "metal_nut", "DI-NUT-300"),
    ]
    for letter, product, model in specs:
        machine = f"M-{letter}-01"
        rows["production_lines"].append(
            Line(line_id=f"L-{letter}", name=f"Fictional {product} line", product_type=product)
        )
        rows["machines"].append(
            Machine(
                machine_id=machine,
                line_id=f"L-{letter}",
                model=model,
                installed_at=START - timedelta(days=30),
            )
        )
        sensor, unit, low, high, critical = LIMITS[machine]
        for i in range(readings_per_machine):
            value = round(rng.uniform(low + 0.3, high - 0.3), 3)
            if letter == "A" and 300 <= i < 306:
                value = critical + 0.5
            if letter == "B" and 900 <= i < 904:
                value = high + 1.0
            if letter == "C" and 1500 <= i < 1503:  # unrelated distractor
                value = critical + 0.2
            missing = i in (100, 301, 1700)
            rows["sensor_readings"].append(
                Reading(
                    reading_id=f"R-{letter}-{i:05d}",
                    machine_id=machine,
                    timestamp=START + timedelta(minutes=i),
                    sensor_type=sensor,
                    value=None if missing else value,
                    unit=unit,
                    quality_flag="missing" if missing else "valid",
                )
            )
        for i in range(12):
            begin = START + timedelta(hours=i * 4)
            produced = 200 if i != 7 else 20
            rejected = (
                14
                if letter == "A" and i == 1
                else 10
                if letter == "B" and i == 4
                else 2
                if i == 7
                else rng.randint(0, 2)
            )
            batch_id = f"B-{letter}-{i:03d}"
            rows["batches"].append(
                Batch(
                    batch_id=batch_id,
                    machine_id=machine,
                    started_at=begin,
                    ended_at=begin + timedelta(hours=4),
                    units_produced=produced,
                    units_rejected=rejected,
                )
            )
            rows["inspections"].append(
                Inspection(
                    inspection_id=f"I-{letter}-{i:03d}",
                    batch_id=batch_id,
                    inspected_at=begin + timedelta(hours=2),
                    asset_id=None,
                    observed_status="defect"
                    if rejected >= 10 or (letter == "C" and i == 5)
                    else "pass",
                )
            )
        rows["maintenance_events"].append(
            Maintenance(
                event_id=f"E-{letter}-001",
                machine_id=machine,
                opened_at=START + timedelta(hours=12),
                closed_at=START + timedelta(hours=13),
                action="inspection",
                status="closed",
                description="Fictional scheduled inspection",
            )
        )
        rows["incidents"].append(
            Incident(
                incident_id=f"N-{letter}-001",
                machine_id=machine,
                start_at=START + timedelta(hours=4),
                end_at=START + timedelta(hours=20),
                summary="Quality review requested; cause undetermined",
                status="open",
            )
        )
        path = Path("data/corpus") / f"manual_{letter}_rev2.pdf"
        rows["documents"].append(
            Document(
                document_id=f"manual_{letter}_rev2",
                revision="2.0",
                effective_from=datetime(2026, 1, 1, tzinfo=UTC),
                effective_to=None,
                machine_id=machine,
                path=path.as_posix(),
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        )
    # Construct every byte before creating the destination.
    payloads = {f"{name}.csv": _csv_bytes(rows[name], model) for name, model in TABLES.items()}
    manifest: dict[str, object] = {
        "dataset_version": VERSION,
        "generator_version": "1.0",
        "seed": seed,
        "reference_time": _stamp(START),
        "readings_per_machine": readings_per_machine,
        "tables": {
            name: {
                "rows": len(rows[name]),
                "sha256": hashlib.sha256(payloads[f"{name}.csv"]).hexdigest(),
            }
            for name in TABLES
        },
    }
    payloads["manifest.json"] = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    output.mkdir(parents=True, exist_ok=False)
    for filename, content in payloads.items():
        (output / filename).write_bytes(content)
    validate(output)
    return manifest


def validate(directory: Path) -> dict[str, object]:
    """Validate byte identity, typed rows, keys, time windows and manual metadata."""
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest["dataset_version"] != VERSION or set(manifest["tables"]) != set(TABLES):
        raise ValueError("unexpected manifest schema")
    parsed: dict[str, list[Row]] = {}
    for name, model in TABLES.items():
        payload = (directory / f"{name}.csv").read_bytes()
        expected = manifest["tables"][name]
        if hashlib.sha256(payload).hexdigest() != expected["sha256"]:
            raise ValueError(f"hash mismatch: {name}")
        with (directory / f"{name}.csv").open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != list(model.model_fields):
                raise ValueError(f"columns mismatch: {name}")
            parsed[name] = [
                model.model_validate(
                    {
                        k: None
                        if v == "" and k in ("value", "asset_id", "machine_id", "effective_to")
                        else v
                        for k, v in record.items()
                    }
                )
                for record in reader
            ]
        if len(parsed[name]) != expected["rows"]:
            raise ValueError(f"row count mismatch: {name}")
        ids = [getattr(row, model.id_field) for row in parsed[name]]
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate ID: {name}")
    keys = {
        name: {getattr(row, model.id_field) for row in parsed[name]}
        for name, model in TABLES.items()
    }
    for row in parsed["machines"]:
        assert isinstance(row, Machine)
        if row.line_id not in keys["production_lines"] or row.machine_id not in LIMITS:
            raise ValueError("invalid machine reference")
    for name in ("batches", "sensor_readings", "maintenance_events", "incidents", "documents"):
        for row in parsed[name]:
            machine_id = row.model_dump()["machine_id"]
            if machine_id is not None and machine_id not in keys["machines"]:
                raise ValueError(f"invalid machine reference: {name}")
    batch_by_id = {row.batch_id: row for row in parsed["batches"] if isinstance(row, Batch)}
    for row in parsed["inspections"]:
        assert isinstance(row, Inspection)
        batch = batch_by_id.get(row.batch_id)
        if batch is None or not batch.started_at <= row.inspected_at <= batch.ended_at:
            raise ValueError("invalid inspection reference/time")
        if row.asset_id is not None:  # no fictional image association in this release
            raise ValueError("unexpected asset reference")
    for row in parsed["sensor_readings"]:
        assert isinstance(row, Reading)
        signal, unit, _, _, critical = LIMITS[row.machine_id]
        if (
            row.sensor_type != signal
            or row.unit != unit
            or row.value is not None
            and row.value > critical + 1
        ):
            raise ValueError("invalid signal, unit or range")
    last_reading: dict[str, datetime] = {}
    for row in parsed["sensor_readings"]:
        assert isinstance(row, Reading)
        previous = last_reading.get(row.machine_id)
        if previous is not None and row.timestamp <= previous:
            raise ValueError("readings must be strictly ordered per machine")
        last_reading[row.machine_id] = row.timestamp
    last_batch: dict[str, datetime] = {}
    for row in parsed["batches"]:
        assert isinstance(row, Batch)
        previous = last_batch.get(row.machine_id)
        if previous is not None and row.started_at < previous:
            raise ValueError("batches must not overlap per machine")
        last_batch[row.machine_id] = row.ended_at
    for name, start, end in (
        ("maintenance_events", "opened_at", "closed_at"),
        ("incidents", "start_at", "end_at"),
    ):
        for row in parsed[name]:
            if getattr(row, start) >= getattr(row, end):
                raise ValueError(f"invalid interval: {name}")
    for row in parsed["documents"]:
        assert isinstance(row, Document)
        letter = row.machine_id.split("-")[1] if row.machine_id else ""
        expected_path = Path("data/corpus") / f"manual_{letter}_rev2.pdf"
        if (
            row.machine_id not in LIMITS
            or row.document_id != expected_path.stem
            or Path(row.path) != expected_path
            or not expected_path.resolve().is_relative_to(Path("data/corpus").resolve())
        ):
            raise ValueError("invalid document path")
        if hashlib.sha256(expected_path.read_bytes()).hexdigest() != row.sha256:
            raise ValueError("manual hash mismatch")
        if row.effective_from > START or row.revision != "2.0":
            raise ValueError("manual revision not effective")
    for group in parsed.values():
        for row in group:
            for value in row.model_dump().values():
                if isinstance(value, datetime) and (
                    value.tzinfo is None or value.utcoffset() != timedelta(0)
                ):
                    raise ValueError("timestamp must be UTC")
    if any("truth" in path.name or "scenario" in path.name for path in directory.iterdir()):
        raise ValueError("private truth must not be in operational directory")
    return cast(dict[str, object], manifest)
