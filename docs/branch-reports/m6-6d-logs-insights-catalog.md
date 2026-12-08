# M6.6d.4: CloudWatch Logs Insights query catalog

## Before running

These are **proposed, unexecuted** Logs Insights QL queries for M6.6c JSON
events. The syntax was checked against the official [QL reference](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CWL_QuerySyntax.html),
[functions](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CWL_QuerySyntax-operations-functions.html)
and [`stats` functions](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CWL_QuerySyntax-Stats.html),
but individual catalog-query execution and numeric parity have not been
verified. The developer later reported a structured-event Fargate smoke test
and four representative query exercises; see the [M6.6 closure report](m6-6-cloudwatch-observability.md).
Historical M6.5 logs are plain text and will not produce these fields.

In the CloudWatch console, select the existing `/ecs/deepinvestigator` log
group and a narrow time range, such as the exact 10–15 minute smoke-test
window. Adjust the environment filter in the examples to your non-secret
deployment label. Logs Insights queries scan uncompressed data and may incur
charges. Avoid repeatedly refreshing query-backed dashboards; cancel unfinished
queries, check current regional pricing and account eligibility, and do not
assume credits make usage free. See [AWS query cost guidance](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/AnalyzingLogData.html).

Grouping below is limited to fixed service/environment labels, normalized route
templates and bounded categories. Never use request IDs, mission IDs, filenames,
raw queries or arbitrary model IDs as custom metric dimensions. Unknown
categories may be `other`. Counts reflect observed log records, not guaranteed
unique operations; no globally unique event ID exists. A stopped standalone
task produces no events, which is not evidence of healthy operation.

All queries assume JSON records emitted by the current application, including
non-negative numeric values with their documented types. `isNumeric` can accept
numeric-looking strings and does not prove integer type, so malformed external
records may differ from the stricter offline validator. `count(field)` is used
for present-field sample counts; verify null-discovery behavior against real
logs before using it as billing or reliability evidence. No query fabricates a
zero for unknown data. Empty windows or zero denominators mean undefined rates,
not 0%. `pct` parity with the offline linear interpolation is not established.

## 1. HTTP completions, statuses and latency

**Purpose:** inspect request count and latency distribution by normalized route
and status. `http.request.completed` is the only request-count source.

```sql
fields route, method, status_code, duration_ms
| filter event = "http.request.completed" and service = "deepinvestigator" and environment = "dev"
| stats count(*) as requests, count(duration_ms) as duration_samples,
        avg(duration_ms) as mean_ms, pct(duration_ms, 50) as p50_ms,
        pct(duration_ms, 95) as p95_ms by route, method, status_code
| sort requests desc
```

**Output/interpretation:** one row per route/method/status; compare
`duration_samples` to `requests` for availability. Null/missing status is not
automatically HTTP 500. Percentiles from small samples are not benchmarks.

**Numeric HTTP error rate:** use this separate query for its exact denominator:

```sql
fields status_code
| filter event = "http.request.completed" and service = "deepinvestigator" and environment = "dev"
| filter isNumeric(status_code) and status_code >= 100 and status_code <= 599
| stats count(*) as valid_statuses,
        sum(if(status_code >= 400, 1, 0)) as numeric_errors
```

**Output/interpretation:** `numeric_errors / valid_statuses`; undefined when
the denominator is zero. This excludes null-status completions. To inspect
unhandled exceptions without double-counting, query `http.request.error`
separately and correlate with null completion events by request ID **and**
service/environment and, when reliably present, log stream. IDs are not
globally unique; repeated or missing IDs make matches ambiguous. This catalog
does not claim to reproduce the offline conservative join in a single query.

## 2. Mission outcomes and persistence

**Purpose:** see observed domain and final-checkpoint outcomes separately.

```sql
fields status, persistence_status, duration_ms
| filter event = "mission.completed" and service = "deepinvestigator" and environment = "dev"
| stats count(*) as executions, count(duration_ms) as duration_samples,
        avg(duration_ms) as mean_ms by status, persistence_status
| sort executions desc
```

**Output/interpretation:** rows are status/persistence combinations. Domain
success is `completed` divided by events with recognized terminal statuses;
persistence success is `success` divided by known `success` + `failure`
persistence outcomes. End-to-end success is `completed` with persistence
`success` divided by events with both outcomes known. A completed mission
with failed persistence is a domain success but not an end-to-end success.
Missing legacy persistence must not enter the known-outcome denominators.
HTTP 202 is not proof of mission success. Abrupt termination or failures before
the instrumented execution can leave no terminal event.

## 3. LLM attempts, failures and retries

**Purpose:** summarize provider attempts—not logical operations.

```sql
fields provider, status, attempt, request_duration_ms
| filter event = "llm.completed" and service = "deepinvestigator" and environment = "dev"
| stats count(*) as attempts, count(attempt) as attempt_samples,
        count(request_duration_ms) as duration_samples,
        sum(if(attempt > 1, 1, 0)) as observed_retry_attempts,
        avg(request_duration_ms) as request_mean_ms,
        pct(request_duration_ms, 95) as request_p95_ms by provider, status
| sort attempts desc
```

**Output/interpretation:** compare `success` and `failure` attempt rows for
the same bounded provider; attempt failure rate uses recognized success and
failure rows only. Attempt numbers restart for each logical LLM operation;
`attempt > 1` counts observed retry attempts, not logical-operation retry rate;
compare `attempt_samples` with `attempts` before interpreting retry counts.
Provider success can precede mission budget exhaustion. Request latency is
application-observed, not inference latency. Historical records may contain
`BedrockProvider`, `OllamaProvider`, or `MockLLMProvider`; group those with the
corresponding lowercase names manually when comparing old data.

**Available inference latency and tokens:** use one query per token field so
each sum has its own eligible and known-value denominator. Example for input:

```sql
fields provider, input_tokens
| filter event = "llm.completed" and service = "deepinvestigator" and environment = "dev"
| filter provider in ["bedrock", "ollama", "BedrockProvider", "OllamaProvider"]
| stats count(*) as eligible_attempts, count(input_tokens) as token_samples,
        sum(input_tokens) as observed_input_tokens by provider
```

**Output/interpretation:** `token_samples / eligible_attempts` is an availability
indicator only after null handling is verified in CloudWatch. Replace
`input_tokens` with `output_tokens` or `total_tokens` for separate denominators.
Mock and `other` are excluded; zero remains an observation, while missing is not
zero. The sum is partial observed usage, **not an authoritative bill**. A
returned response rejected by the mission budget can still consume tokens.

For inference latency, use `inference_duration_ms` in place of `input_tokens`
and `avg(...)`, `pct(..., 50)`, `pct(..., 95)` in place of `sum(...)`, with the
same provider filter and separate sample count. Do not substitute request
duration for missing inference latency.

## 4. Tool executions

**Purpose:** observe tool outcomes and elapsed time without arguments or output.

```sql
fields tool_name, status, duration_ms
| filter event = "tool.completed" and service = "deepinvestigator" and environment = "dev"
| stats count(*) as executions, count(duration_ms) as duration_samples,
        avg(duration_ms) as mean_ms, pct(duration_ms, 95) as p95_ms by tool_name, status
| sort executions desc
```

**Output/interpretation:** status rows support success/failure counts; failure
rate denominator is recognized `success` + `failure` executions only. Unknown
outcomes must be reported separately. Tool success does not imply mission success.

## 5. Document ingestion

**Purpose:** observe ingestion outcomes and reported chunk counts.

```sql
fields storage_backend, status, duration_ms, chunk_count
| filter event = "document.ingestion.completed" and service = "deepinvestigator" and environment = "dev"
| stats count(*) as attempts, count(duration_ms) as duration_samples,
        avg(duration_ms) as mean_ms, count(chunk_count) as chunk_samples,
        sum(chunk_count) as reported_chunks by storage_backend, status
| sort attempts desc
```

**Output/interpretation:** calculate outcome rates over recognized success and
failure rows. For chunk coverage and totals, use only the `success` rows:
`chunk_samples / successful attempts`. Repeated ingestion can report the same
chunks again; this is **reported chunks**, not unique new chunks. Page counts
are unavailable. Unexpected failures outside instrumented boundaries may not
produce terminal events.

## 6. Retrieval

**Purpose:** inspect search outcomes, duration, top-k and result-count coverage.

```sql
fields status, strategy, duration_ms, requested_top_k, retrieved_count
| filter event = "retrieval.completed" and service = "deepinvestigator" and environment = "dev"
| stats count(*) as searches, count(duration_ms) as duration_samples,
        avg(duration_ms) as mean_ms, count(requested_top_k) as top_k_samples,
        avg(requested_top_k) as mean_top_k, count(retrieved_count) as result_samples,
        sum(retrieved_count) as returned_results by status, strategy
```

**Output/interpretation:** use recognized success/failure rows for outcome rates;
returned counts are eligible only on success. A missing strategy on failure is
not evidence of a particular strategy failing. Result count is yield, **not**
Recall@k, relevance, or retrieval quality. To measure zero-result rate without
confusing missing counts with zero, inspect successful records separately:

```sql
filter event = "retrieval.completed" and service = "deepinvestigator" and environment = "dev" and status = "success"
| filter isNumeric(retrieved_count) and retrieved_count >= 0
| stats count(*) as known_results, sum(if(retrieved_count = 0, 1, 0)) as zero_results
```

Divide `zero_results` by `known_results` only when the denominator is nonzero.
Offline validation additionally flags returned counts greater than valid top-k;
the aggregate query above does not silently correct them.

## 7. Citation verification

**Purpose:** sum the same eligible checked/removed pairs used by the offline
ratio. A complete valid retained count must satisfy the verifier invariant;
missing retained is allowed by the offline implementation.

```sql
fields findings_checked, findings_retained, findings_removed
| filter event = "citation.verification.completed" and service = "deepinvestigator" and environment = "dev" and status = "success"
| filter isNumeric(findings_checked) and isNumeric(findings_removed)
| filter findings_checked >= 0 and findings_removed >= 0 and findings_removed <= findings_checked
| filter not ispresent(findings_retained) or (isNumeric(findings_retained) and findings_retained >= 0 and findings_retained + findings_removed = findings_checked)
| stats count(*) as paired_events, sum(findings_checked) as checked,
        sum(findings_removed) as removed
```

**Output/interpretation:** removal ratio is `removed / checked` when checked is
nonzero; a valid 0/0 pair contributes to `paired_events` but not a defined
ratio. This is **not hallucination rate or citation correctness**. Run a
separate count of all successful verification events to calculate paired-event
coverage. Because JSON null discovery and integer typing can differ from the
offline validator, this query is an approximation until remotely verified;
do not equate missing, null, invalid and numeric-string retained values without
checking actual CloudWatch behavior.

## Correlation and limitations

For a single known, non-sensitive identifier, inspect the event timeline:

```sql
fields @timestamp, @logStream, event, request_id, mission_id, status
| filter request_id = "<REQUEST_ID>" or mission_id = "<MISSION_ID>"
| sort @timestamp asc
| limit 100
```

Use IDs for investigation only, not dimensions; never paste credentials or raw
payloads into queries. `http.request.error` and a null completion are two
events for one observed request. Mission and retrieval are currently separate
paths under Mock. These queries are not custom metrics, dashboards or alarms;
no AWS resources were created for this catalog.
