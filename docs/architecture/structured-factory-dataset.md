# R6d.1: fictional operational dataset boundary

The generator is an offline source of *observations*, not an inference tool.
Each CSV is a relational table with a stable primary key. Foreign keys are
validated on load; there is no SQL database or agent-facing query tool yet.

| Table | Primary key | Foreign keys | Important fields |
|---|---|---|---|
| production_lines | line_id | — | name, product_type |
| machines | machine_id | line_id | model, installed_at |
| batches | batch_id | machine_id | started_at, ended_at, units_produced, units_rejected |
| sensor_readings | reading_id | machine_id | timestamp, sensor_type, value, unit, quality_flag |
| inspections | inspection_id | batch_id | inspected_at, asset_id (null), observed_status |
| maintenance_events | event_id | machine_id | opened_at, closed_at, action, status, description |
| incidents | incident_id | machine_id | start_at, end_at, summary, status |
| documents | document_id | machine_id | revision, effective_from, effective_to, path, sha256 |

Signals and ranges come from the three local fictional revision-2 manuals,
effective 2026-01-01: forming_temperature 70–80 °C (>85 critical),
cable_tension 18–24 N (>30 critical), press_force 12–16 kN (>20 critical).
The CSV unit string `degC` is an ASCII serialization of °C. Only these primary
signals are generated. Out-of-range values are deliberate observations, not
invalid numeric data. Missing readings have empty values and `missing` flags;
they must interrupt rather than bridge consecutive-excursion calculations.

Inspection status describes a sample and must not be used to calculate the
population reject rate; that uses batch counts. Incidents contain no diagnosis.
Private scenario truth and MVTec labels are not part of this dataset and must
remain in separate, non-agent-accessible evaluation storage when developed.
The document references point to existing manuals; no PDFs or visual assets
are generated or modified. Their association with synthetic operation is
fictional. A future SQL load must preserve keys, checks, UTC timestamps and
read-only separation, but is deliberately outside this slice.

## R6d.2 in-memory analytical view

`FactoryAnalytics` validates the complete CSV directory, then inserts only its
eight allowlisted tables into an in-memory SQLite database with primary keys,
foreign keys, check constraints and machine/time indexes. The connection is
switched to query-only mode with a deny-by-default SQL authorizer. Public
requests are typed Pydantic contracts, never SQL or filesystem paths.

`RecordQuery` returns up to 500 records per page, sorted by primary key.
`AnalysisQuery` supports count, valid/missing count, min, max, arithmetic mean,
median, population standard deviation, strict threshold violation count/rate,
and sampled-inspection defect rate. Grouping supports machine, line and (for
sensor metrics) sensor type. Filters support machine, line, batch or sensor
where meaningful, plus a half-open UTC interval `[start_at, end_at)`.

Missing values are excluded from numeric statistics and violation-rate
denominators; valid_count and missing_count expose both sides. A threshold
includes a unit; `above` means strictly greater and `below` strictly less,
so equality is not a violation. Defect rate is defect inspection count divided
by sampled inspection count, **not** population batch rejection rate. Empty
ungrouped counts are zero and undefined statistics/rates null; an empty
grouped selection returns no groups. Incompatible units are rejected.

Provenance includes dataset version, manifest SHA-256, source table, applied
filters, calculation, units, numerator/denominator and record IDs. At most
50 IDs are included; the complete sorted ID list is represented by its count
and SHA-256 digest. These are reproducibility aids, not causal proof. Fictional
data and small inspection denominators remain explicit limitations. No agent,
LLM or API integration is included.

## R6d.4 offline evaluation

The [versioned cases](../../evals/datasets/structured_analytics_v1.json) pin the
operational manifest and cover record selection, numeric statistics, boundaries,
missingness, sampled-inspection rates, empty results and expected rejections.
The [runner](../../evals/run_structured_analytics.py) derives references from
original CSVs using only standard-library CSV and statistics code, separate
from `FactoryAnalytics`; calls are made through an isolated `ToolRegistry`.
Reported numerical comparisons use absolute and relative tolerances of
1e-10. Latency is measured after one warm-up per tool; P50 is the median and
P95 the nearest-rank 95th percentile across all 25 executions, including
expected rejections. This small, deterministic synthetic case set tests
mechanics, not generalization or mission-level quality.

## R6d.3 opt-in native tools

`QueryDatasetTool` (`query_dataset`) wraps `RecordQuery` and returns a bounded
record page, total match count and provenance. `CalculateStatisticsTool`
(`calculate_statistics`) wraps `AnalysisQuery` and returns grouped results with
units, numerator/denominator where meaningful, missing counts and source IDs.
Both expose Pydantic-generated JSON parameter schemas and follow the existing
`ControlledTool` / `ToolResult` protocol. Tool arguments are decoded as strict
JSON: unknown fields, stringified numbers, invalid UTC timestamps, arbitrary
SQL, paths and unsupported operations fail. Errors are sanitized; internal
exceptions and dataset locations are not returned. The dataset path is supplied
by trusted application construction, never by a tool call. Neither adapter is
registered in the default mission registry; R6e will decide whether and how
their results become trusted evidence. No private answer keys are loaded.
