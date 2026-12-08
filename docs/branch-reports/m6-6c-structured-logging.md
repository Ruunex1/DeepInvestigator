# M6.6c: structured application logging

## Executive summary and historical baseline

Standard-library JSON events provide local request/mission correlation and
bounded operational signals. This report records local validation; the new
events have not been validated on Fargate. M6.6b observations below were
provided by the developer and were not re-queried for this work.

Two historical Fargate streams contained 41 unique events and 25 HTTP access
events: 24 HTTP 200, one 202, no observed 4xx/5xx. Seventeen were `/health`
(68%); there were nine distinct method/path combinations, peak seven requests
per minute and two graceful shutdowns. Eight Logs Insights exercises succeeded:
recent logs, status aggregation, HTTP errors, lifecycle, textual exceptions,
cross-stream aggregation, method/path aggregation and `bin(1m)` time series.
Approximately 27.3 KB was cumulatively scanned including repeated attempts;
billing impact was not independently verified. Cross-stream analysis required
explicitly changing SOURCE time range from `START=-1h` to `START=-168h` after
the console-selected range omitted the older stream. The internal cause is
unknown. No infrastructure was created during M6.6b.

| Historical measurement | Test 1 | Test 2 |
| --- | ---: | ---: |
| Task creation to start | 18.663 s | 15.024 s |
| Image pull | 3.614 s | 4.582 s |
| Task stopping to stopped | 37.042 s | 35.463 s |
| Full lifecycle | 230.866 s | 362.988 s |
| Log events / HTTP requests | 14 / 6 | 27 / 19 |
| Uvicorn initialization / shutdown | 2 / 101 ms | 3 / 101 ms |

These are limited smoke-test observations, not production benchmarks. ECS
lifecycle durations are not HTTP request latency. The historical plain-text
access logs contained no request-duration field; adjacent timestamps were not
used to infer one.

## Architecture and configuration

The standard-library logger emits one JSON line per application event to
stdout. The base fields are UTC ISO-8601 `timestamp` (string), `level` (INFO),
`event` (string), `service` (`deepinvestigator`), `environment` (string), and
nullable `request_id` and `mission_id` (strings). `DEEPINVESTIGATOR_LOG_LEVEL`
defaults to `INFO`; `DEEPINVESTIGATOR_ENVIRONMENT` defaults to `local` and is a
trusted non-secret deployment label. Initialization occurs during FastAPI
lifespan startup; callers operating outside that lifespan must explicitly call
`configure_logging`. Reinitialization replaces the application handler and
does not add duplicate Uvicorn exception filters.

Request IDs are generated or accepted after a 1–64 character alphanumeric,
underscore or hyphen validation, returned as `X-Request-ID`, and propagated
with context variables. Mission execution sets and resets mission context.
HTTP events use route templates or `<unmatched>`, not raw URLs. Existing Uvicorn
access logging is disabled after startup; a narrowly scoped filter redacts
exception-bearing `uvicorn.error` records while retaining the error signal.

## Event schema

All events carry the base fields. Durations below are non-negative monotonic
elapsed milliseconds; integer counts are measured when present. Optional
provider measurements may be JSON null. Status and categorical strings are
allow-listed; unknown values become `other`. Fields are emitted at these
boundaries, without serializing domain objects:

| Event | Additional fields and meaning |
| --- | --- |
| `http.request.completed` | `method`, normalized `route`, nullable integer `status_code`, numeric `duration_ms`; null status means no response reached middleware. |
| `http.request.error` | `error_type=unhandled_exception`; emitted before re-raising. It shares the request ID with the completion event, not a second request. |
| `mission.completed` | `status`, `duration_ms`, nullable `provider`, `model_id`, integer `steps_used`, `tool_calls`, `retry_count`, nullable `token_usage`, `evidence_count`, `findings_count`, nullable sanitized `error_type`. |
| `tool.completed` | `tool_name`, `status`, `duration_ms`, nullable `error_type`; one event per executed tool boundary. |
| `document.ingestion.completed` | `storage_backend`, `status`, `duration_ms`, `chunk_count` on success or sanitized `error_type` on handled failure. Page count is unavailable. |
| `retrieval.completed` | `status`, `duration_ms`, `requested_top_k`, and on success `retrieved_count` and `strategy`; failures contain sanitized `error_type`. |
| `llm.completed` | Provider attempt: `provider`, `model_id`, `status`, `request_duration_ms`, `attempt`; successful responses include nullable `inference_duration_ms`, `input_tokens`, `output_tokens`, `total_tokens`, `stop_reason`; failures include `error_type`. |
| `citation.verification.completed` | `status`, `duration_ms`, `findings_checked`, `findings_retained`, `findings_removed`; counts represent the existing evidence-ID filter, not hallucination quality. |

Mission, tool, provider and citation events share mission and request context
when executed inside a request. Separate requests retrieving a mission have new
request IDs. One `llm.completed` represents an individual provider attempt;
attempt numbering restarts for each logical LLM operation. Retry counts belong
to the mission. Provider success does not imply mission success: available token
usage is logged before a response can exhaust the mission token budget. Unknown
provider measurements are null, measured zero remains zero, and Mock token and
inference measurements are null rather than real LLM usage. Mission aggregates
retain legacy API semantics and may coalesce unknown values to zero.

## Privacy and tested boundaries

A real Uvicorn subprocess revealed exception messages in stderr tracebacks;
the Uvicorn exception-record filter redacts that tested path. A separate review
found arbitrary strings could pass through allow-listed field names; bounded
categories now map unrecognized values to `other`, losing exact identifiers.
Synthetic sentinel tests covered query, body, document, filename, objective,
tool and provider payloads, headers, cookies, dynamic paths and exceptions in
the tested paths. Raw access lines were suppressed in the real-process test.

This is not a universal privacy guarantee. External handlers, third-party
loggers, custom logging configuration, response payloads and non-exception
library messages are outside the tested boundary. A valid caller-supplied
request ID is deliberately logged: callers must not put secrets in it. Trusted
environment labels must also be non-sensitive. The logger does not intentionally
emit raw prompts, completions, queries, document text, credentials or tool data.

## Validation and local observation

The original baseline was 51 regression tests; the final local suite contains
73 tests, including 22 additional observability tests. These cover HTTP context
and concurrency, schema and redaction, provider attempts/retries and budgets,
tool and retrieval outcomes, citation counters and real Uvicorn privacy. The
existing Starlette TestClient deprecation warning remains; the ingestion test
also exposes the `HTTP_422_UNPROCESSABLE_ENTITY` deprecation warning.

The actual production-app local smoke test used one loopback Uvicorn worker,
Mock provider, local storage, a temporary synthetic PDF and isolated checkpoints.
It observed 13 valid single-line JSON events: six HTTP completions (five 200,
one 202), zero HTTP errors, one ingestion, one retrieval, one mission, one tool,
two provider attempts and one citation verification. One document and one chunk
were indexed; top-k 2 returned one result. Citation counters were 0/0/0.
Ingestion took 63 ms and the Mock mission 32 ms in that run. Mock tokens and
inference latency were unavailable. Request and mission correlation passed;
tested sentinels did not appear in stdout or stderr. Uvicorn shut down gracefully
and the fixture cleaned its temporary PDF, logs and checkpoint. Retrieval and
Mock mission were separate paths: the default mission did not invoke RAG. These
single-run durations are not performance benchmarks.

Observed sanitized example (timestamp omitted for brevity):

```json
{"event":"retrieval.completed","request_id":"smoke-search","mission_id":null,"status":"success","duration_ms":0.0,"requested_top_k":2,"retrieved_count":1,"strategy":"hashing-dense-v1"}
```

## Proposed CloudWatch Logs Insights queries

These queries are proposed for the new JSON schema, **not remotely validated**.
Select the intended log group and a narrow time range. Count requests from
`http.request.completed` only; correlate `http.request.error` by request ID
to classify null-status exceptions rather than counting it as a second request.

```sql
filter event = "http.request.completed"
| stats count(*) as requests by route, status_code
```

```sql
filter event = "http.request.completed" and ispresent(duration_ms)
| stats avg(duration_ms) as avg_ms, pct(duration_ms, 95) as p95_ms by route
```

```sql
filter event = "http.request.completed" and (status_code >= 400 or not ispresent(status_code))
| fields @timestamp, request_id, route, status_code
```

```sql
filter event = "mission.completed"
| stats count(*) as executions, avg(duration_ms) as avg_ms by status
```

```sql
filter event = "llm.completed"
| stats count(*) as attempts, sum(input_tokens) as input_tokens, sum(output_tokens) as output_tokens by provider, status, attempt
```

For token aggregates, run a separate query filtering `ispresent(input_tokens)`
and `ispresent(output_tokens)` and exclude `provider = "mock"`; do not treat
null as zero. Attempts with `attempt > 1` indicate retries within an operation,
not globally unique logical operations.

```sql
filter event = "tool.completed" and ispresent(duration_ms)
| stats count(*) as executions, avg(duration_ms) as avg_ms by tool_name, status
```

```sql
filter event = "document.ingestion.completed" and status = "success"
| stats count(*) as documents, sum(chunk_count) as chunks by storage_backend
```

```sql
filter event = "retrieval.completed" and status = "success" and ispresent(duration_ms)
| stats count(*) as searches, avg(duration_ms) as avg_ms, sum(retrieved_count) as results
```

```sql
filter event = "citation.verification.completed"
| stats sum(findings_checked) as checked, sum(findings_retained) as retained, sum(findings_removed) as removed
```

```sql
filter request_id = "<REQUEST_ID>" or mission_id = "<MISSION_ID>"
| fields @timestamp, event, request_id, mission_id, status
| sort @timestamp asc
```

## Remaining work

M6.6d.2 adds `persistence_status` (`success` or `failure`) to terminal mission
events: it describes the final checkpoint save only, independently of the
mission's domain `status`. A `checkpoint_error` category reports failure without
changing exception propagation or mission state. Provider attempt labels are
normalized to `mock`, `bedrock`, `ollama`, or `other`. Unexpected provider and
ingestion exceptions now emit sanitized failure events before propagating.
Logical LLM operation IDs, legacy aggregate-token semantics, page counts and
remote validation remain deferred. Offline aggregation is documented in the
[M6.6d report](m6-6d-offline-metrics.md).

M6.3b live Bedrock inference is blocked; new structured events have not been
validated on Fargate. Retrieval remains in-memory and checkpoints ephemeral on
Fargate. Page count is unavailable in ingestion results. No distributed tracing,
EMF, dashboards, alarms or custom CloudWatch metrics are implemented. The
historical Git-to-ECR-image provenance is unverified. M6.6d should define a small
set of cost-reviewed log-derived metrics and explicit unknown/missing semantics;
M6.6f requires separate approval for controlled runtime validation.
