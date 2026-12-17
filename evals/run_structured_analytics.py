"""Independent CSV references for the opt-in structured-analytics tool benchmark."""

import argparse
import csv
import hashlib
import json
import math
import statistics
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from deepinvestigator.datasets.analytics import FactoryAnalytics
from deepinvestigator.domain.models import ToolResultStatus
from deepinvestigator.llm.models import ToolCall
from deepinvestigator.tools.registry import ToolRegistry
from deepinvestigator.tools.structured_analytics import CalculateStatisticsTool, QueryDatasetTool

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "evals/datasets/structured_analytics_v1.json"
DEFAULT_DATASET = ROOT / "data/synthetic/factory-operational-v1"
DEFAULT_REPORT = ROOT / "evals/reports/structured_analytics_v1_report.json"
ID_FIELDS = {
    "production_lines": "line_id",
    "machines": "machine_id",
    "batches": "batch_id",
    "sensor_readings": "reading_id",
    "inspections": "inspection_id",
    "maintenance_events": "event_id",
    "incidents": "incident_id",
    "documents": "document_id",
}
TIME_FIELDS = {
    "batches": "started_at",
    "sensor_readings": "timestamp",
    "inspections": "inspected_at",
    "maintenance_events": "opened_at",
    "incidents": "start_at",
    "documents": "effective_from",
}


def _read(dataset: Path) -> dict[str, list[dict[str, str]]]:
    result = {}
    for table in ID_FIELDS:
        with (dataset / f"{table}.csv").open(encoding="utf-8", newline="") as stream:
            result[table] = list(csv.DictReader(stream))
    return result


def _selected(
    tables: dict[str, list[dict[str, str]]], table: str, filters: dict[str, str]
) -> list[dict[str, str]]:
    machines = {r["machine_id"]: r for r in tables["machines"]}
    batches = {r["batch_id"]: r for r in tables["batches"]}
    selected = []
    for row in tables[table]:
        machine_id = (
            batches[row["batch_id"]]["machine_id"]
            if table == "inspections"
            else row.get("machine_id", "")
        )
        line_id = (
            row["line_id"]
            if table in ("production_lines", "machines")
            else machines[machine_id]["line_id"]
        )
        dimensions = {
            "machine_id": machine_id,
            "line_id": line_id,
            "batch_id": row.get("batch_id", ""),
            "sensor_type": row.get("sensor_type", ""),
        }
        if any(
            dimensions[key] != value
            for key, value in filters.items()
            if key in dimensions and value is not None
        ):
            continue
        time_col = TIME_FIELDS.get(table)
        if time_col:
            when = datetime.fromisoformat(row[time_col].replace("Z", "+00:00"))
            if filters.get("start_at") and when < datetime.fromisoformat(
                filters["start_at"].replace("Z", "+00:00")
            ):
                continue
            if filters.get("end_at") and when >= datetime.fromisoformat(
                filters["end_at"].replace("Z", "+00:00")
            ):
                continue
        selected.append({**row, "_line_id": line_id, "_machine_id": machine_id})
    return sorted(selected, key=lambda row: row[ID_FIELDS[table]])


def _reference(tables: dict[str, list[dict[str, str]]], case: dict[str, Any]) -> dict[str, Any]:
    args = case["arguments"]
    filters = args.get("filters", {})
    if case["kind"] == "record":
        table = args["table"]
        matches = _selected(tables, table, filters)
        offset, limit = args.get("offset", 0), args.get("limit", 100)
        return {
            "table": table,
            "total_count": len(matches),
            "groups": [
                {
                    "key": None,
                    "rows": matches[offset : offset + limit],
                    "value": None,
                    "numerator": None,
                    "denominator": None,
                }
            ],
        }
    metric = args["metric"]
    table = "inspections" if metric == "defect_rate" else "sensor_readings"
    matches = _selected(tables, table, filters)
    group_by = args.get("group_by")
    groups: dict[str | None, list[dict[str, str]]] = {}
    if group_by:
        for row in matches:
            key = (
                row["_line_id"]
                if group_by == "line_id"
                else row["_machine_id"]
                if group_by == "machine_id"
                else row["sensor_type"]
            )
            groups.setdefault(key, []).append(row)
    else:
        groups[None] = matches
    output = []
    for key, rows in sorted(groups.items(), key=lambda item: item[0] or ""):
        values = [float(row["value"]) for row in rows if row.get("value")]
        numerator = denominator = None
        if metric == "count":
            value: float | int | None = len(rows)
        elif metric == "valid_count":
            value = len(values)
        elif metric == "missing_count":
            value = len(rows) - len(values)
        elif metric == "min":
            value = min(values) if values else None
        elif metric == "max":
            value = max(values) if values else None
        elif metric == "mean":
            value = statistics.mean(values) if values else None
        elif metric == "median":
            value = statistics.median(values) if values else None
        elif metric == "pstdev":
            value = statistics.pstdev(values) if values else None
        elif metric == "defect_rate":
            numerator = sum(row["observed_status"] == "defect" for row in rows)
            denominator = len(rows)
            value = numerator / denominator if denominator else None
        else:
            threshold = args["threshold"]
            numerator = sum(
                v > threshold if args.get("direction", "above") == "above" else v < threshold
                for v in values
            )
            denominator = len(values)
            value = (
                numerator
                if metric == "violation_count"
                else numerator / denominator
                if denominator
                else None
            )
        output.append(
            {
                "key": key,
                "rows": rows,
                "value": value,
                "numerator": numerator,
                "denominator": denominator,
            }
        )
    return {"table": table, "total_count": len(matches), "groups": output}


def _ids_digest(ids: list[str]) -> str:
    return hashlib.sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest()


def _compare(
    case: dict[str, Any], result: Any, reference: dict[str, Any] | None, manifest_sha256: str
) -> dict[str, bool]:
    if case["kind"] == "reject":
        return {
            "rejection": result.status is ToolResultStatus.FAILURE
            and bool(result.error)
            and not result.output
            and not any(token in result.error.lower() for token in ("traceback", "sqlite", "path:"))
        }
    is_record = case["kind"] == "record"
    checks = {"selection": False, "provenance": False}
    if not is_record:
        checks["numeric"] = False
    if case["id"] in ("record_empty", "missing_a", "empty_mean"):
        checks["missing_empty"] = False
    if result.status is not ToolResultStatus.SUCCESS or reference is None:
        return checks
    actual_groups = [result.output] if is_record else result.output.get("results", [])
    refs = reference["groups"]
    selection = len(actual_groups) == len(refs)
    numeric = selection
    provenance = selection
    missing_empty = selection
    if is_record:
        selection &= result.output.get("total_count") == reference["total_count"]
    for actual, expected in zip(actual_groups, refs, strict=False):
        rows = expected["rows"]
        ids = sorted(row[ID_FIELDS[reference["table"]]] for row in rows)
        record_ids = (
            [r[ID_FIELDS[reference["table"]]] for r in actual["rows"]] if is_record else None
        )
        if is_record:
            selection &= record_ids == ids
            for source, output in zip(rows, actual["rows"], strict=False):
                selection &= all(
                    str(output[k]) == v if v else output[k] is None
                    for k, v in source.items()
                    if not k.startswith("_")
                )
        else:
            selection &= actual["group"] == expected["key"]
            value = actual["value"]
            wanted = expected["value"]
            numeric &= (value is None and wanted is None) or (
                isinstance(value, (int, float))
                and isinstance(wanted, (int, float))
                and math.isclose(value, wanted, rel_tol=1e-10, abs_tol=1e-10)
            )
            missing_empty &= actual["missing_count"] == (
                sum(r["value"] == "" for r in rows)
                if reference["table"] == "sensor_readings"
                else 0
            )
            missing_empty &= actual["valid_count"] == (
                sum(r["value"] != "" for r in rows)
                if reference["table"] == "sensor_readings"
                else len(rows)
            )
        prov = actual["provenance"]
        provenance &= prov["dataset_version"] == "factory-operational-v1"
        provenance &= prov["manifest_sha256"] == manifest_sha256
        provenance &= prov["source_table"] == reference["table"]
        provenance &= prov["record_count"] == len(ids)
        provenance &= prov["record_ids"] == ids[:50]
        provenance &= prov["record_ids_sha256"] == _ids_digest(ids)
        provenance &= prov["ids_truncated"] == (len(ids) > 50)
        provenance &= bool(prov["calculation"]) and bool(prov["missing_handling"])
        provenance &= all(
            prov["filters"].get(k) == v for k, v in case["arguments"].get("filters", {}).items()
        )
        if not is_record:
            provenance &= prov["numerator"] == expected["numerator"]
            provenance &= prov["denominator"] == expected["denominator"]
            units = (
                {row["unit"] for row in rows} if reference["table"] == "sensor_readings" else set()
            )
            metric = case["arguments"]["metric"]
            expected_unit = (
                "fraction"
                if metric.endswith("rate")
                else next(iter(units))
                if units and metric in ("min", "max", "mean", "median", "pstdev")
                else "count"
            )
            provenance &= prov["unit"] == expected_unit
            provenance &= bool(prov["limitations"])
    checks["selection"] = bool(selection)
    checks["provenance"] = bool(provenance)
    if "numeric" in checks:
        checks["numeric"] = bool(numeric)
    if "missing_empty" in checks:
        checks["missing_empty"] = bool(missing_empty and selection and numeric)
    return checks


def evaluate(dataset: Path, specification: Path = SPEC) -> dict[str, Any]:
    spec = json.loads(specification.read_text(encoding="utf-8"))
    manifest_sha256 = hashlib.sha256((dataset / "manifest.json").read_bytes()).hexdigest()
    if manifest_sha256 != spec["manifest_sha256"]:
        raise ValueError("dataset manifest identity differs from frozen evaluation")
    tables = _read(dataset)
    analytics = FactoryAnalytics(dataset)
    registry = ToolRegistry([QueryDatasetTool(analytics), CalculateStatisticsTool(analytics)])
    for tool, args in (
        ("query_dataset", {"table": "machines", "limit": 1}),
        ("calculate_statistics", {"metric": "count"}),
    ):
        registry.execute(ToolCall(id="warm", name=tool, arguments=args))
    cases = []
    latencies = []
    for case in spec["cases"]:
        reference = None if case["kind"] == "reject" else _reference(tables, case)
        started = time.perf_counter_ns()
        result = registry.execute(
            ToolCall(id=case["id"], name=case["tool"], arguments=case["arguments"])
        )
        elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
        latencies.append(elapsed_ms)
        checks = _compare(case, result, reference, manifest_sha256)
        cases.append(
            {
                "id": case["id"],
                "kind": case["kind"],
                "passed": all(checks.values()),
                "checks": checks,
                "status": result.status.value,
            }
        )

    def tally(check: str) -> dict[str, int]:
        eligible = [case for case in cases if check in case["checks"]]
        return {"passed": sum(case["checks"][check] for case in eligible), "total": len(eligible)}

    ordered = sorted(latencies)
    return {
        "evaluation_version": spec["version"],
        "dataset_version": spec["dataset_version"],
        "manifest_sha256": manifest_sha256,
        "case_count": len(cases),
        "case_pass": {"passed": sum(case["passed"] for case in cases), "total": len(cases)},
        "metrics": {
            key: tally(key)
            for key in ("numeric", "selection", "provenance", "rejection", "missing_empty")
        },
        "latency_ms": {
            "scope": "warm isolated-registry tool executions, including rejections",
            "n": len(ordered),
            "p50": statistics.median(ordered),
            "p95_nearest_rank": ordered[math.ceil(0.95 * len(ordered)) - 1],
        },
        "numeric_tolerance": {"relative": 1e-10, "absolute": 1e-10},
        "cases": cases,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    report = evaluate(args.dataset)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "case_pass": report["case_pass"],
                "metrics": report["metrics"],
                "latency_ms": report["latency_ms"],
            },
            sort_keys=True,
        )
    )
    if report["case_pass"]["passed"] != report["case_pass"]["total"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
