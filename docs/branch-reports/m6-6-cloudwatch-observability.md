# M6.6: CloudWatch and observability closure

## Evidence and validated scope

This report records developer-supplied manual deployment and CloudWatch results.
They were not independently queried during this documentation task. M6.6 is
closed within the reported successful-path smoke-test scope; it is not a
production-readiness or failure-path certification.

A clean detached Git worktree at source commit
`9358d9218ff7e41a572fd1fce4491b72993c1bc3` was used for a Linux/amd64 image
build with an OCI revision label. The reported build took 14.2 seconds and the
local image size was 210,789,006 bytes. Private ECR tag `9358d92` had digest
`sha256:9342e69d5583e8418c4ad119df15eb13b90c845dbd85837fbf24fa2414aad071`
and compressed size 83,755,314 bytes; six of seven image layers were reused.
The runtime image digest matched the published digest. This is the reported
build provenance and digest match, not a claim of byte-for-byte reproducibility.

The standalone ECS Fargate task ran in `eu-north-1` on cluster
`deepinvestigator-dev`, task definition `deepinvestigator:2`, with 0.5 vCPU,
1 GiB RAM and 20 GiB ephemeral storage. Task and container were HEALTHY. The
application used Mock and S3. Health returned HTTP 200; listing returned three
PDFs; ingestion indexed 14 chunks; retrieval returned two results on pages 4
and 5 using `hashing-dense-v1`; mission creation returned HTTP 202. The terminal
mission event reported completed and checkpoint persistence success, with two
successful Mock provider calls, one successful `echo_objective` call and zero
retries. HTTP response request IDs correlated with structured logs, and mission
events shared a mission ID and creation request ID. Retrieval and Mock mission
were separate smoke-test paths; the mission did not invoke RAG.

## Four reported Logs Insights exercises

The developer reported four successfully executed representative queries in
`/ecs/deepinvestigator`. Their **exact query texts were not supplied**; the
descriptions and results below are recorded without reconstructing the QL or
claiming that every query in the existing [catalog](m6-6d-logs-insights-catalog.md)
was executed.

### 1. Event distribution

The query scanned 26 log records, of which 18 were structured JSON events.
Seven event families were observed: 11 `http.request.completed`, 2
`llm.completed`, and one each of `document.ingestion.completed`,
`retrieval.completed`, `mission.completed`, `citation.verification.completed`,
and `tool.completed`. Reported scan volume was 6.9 KB and execution time 1.0 s.

### 2. HTTP metrics

The query reported 11 requests: ten HTTP 200, one HTTP 202 and no observed HTTP
errors. Seven were health checks; their mean, p50 and p95 were 0.5859, 0.47 and
1.32 ms respectively. S3 listing took 64.96 ms, PDF ingestion endpoint 56.481
ms, retrieval endpoint 1.44 ms, and mission endpoint 5.894 ms. Parameterized
route templates appeared. Query execution time was 1.2 s.

### 3. AI execution metrics

| Operation | Executions | Reported average duration |
| --- | ---: | ---: |
| Document ingestion | 1 | 55.205 ms |
| Retrieval | 1 | 0.302 ms |
| Mock provider request | 2 | 0.067 ms |
| Tool execution | 1 | 0.023 ms |
| Citation verification | 1 | 0.011 ms |
| Mission | 1 | 4 ms |

All observed operations succeeded. Non-applicable latency fields were blank.
Mock provider timings are not real LLM inference timings.

### 4. AI business metrics

The reported values were 14 indexed chunks, two retrieved results, one tool
call and zero retries. Raw citation events contained zero findings checked,
retained and removed; raw Mock token usage and inference latency were null.
Some CloudWatch aggregated fields appeared blank, including citation counters
and token sample counts. The cause was not established: blank must not be
interpreted as a measured zero, and this result does not validate every catalog
query or establish exact CloudWatch/offline-aggregator parity.

## Shutdown and cost

Reported startup was 13.718 s, image pull 3.696 s, total task lifecycle 244.696 s
and shutdown 47.4 s. Final task status was STOPPED with container exit code 0;
zero running tasks remained and network-interface deletion was confirmed.
Estimated Fargate plus public IPv4 cost was approximately USD 0.0022 using
previously assumed indicative rates. Actual AWS billing and credit consumption
were not verified. Existing ECR images, IAM roles, ECS cluster, task definitions
and CloudWatch log group were intentionally retained; retained resources may
continue to incur charges.

## Limitations and deferred work

- The environment field was `local` in AWS logs. Set it to `dev` through
  deployment configuration in a future revision; do not reinterpret historical
  events as `dev`.
- M6.3b live Bedrock inference remains blocked by authorization. Missing token
  usage must not be interpreted as zero consumption.
- No AWS runtime failure-path validation was performed. Zero findings provide no
  meaningful citation-quality conclusion; small smoke-test samples are not
  performance benchmarks.
- Checkpoint write success does not establish durable cross-task persistence;
  retrieval remains in-memory. The API still lacks authentication and TLS.
- Privacy validation is bounded, not a universal guarantee. CloudWatch query
  semantics may differ from the offline metrics aggregator, whose selected
  oracle verifies 178 of 707 leaf paths.
- EMF, custom CloudWatch metrics, alarms, dashboards, Container Insights and
  OpenTelemetry remain deferred. Base image tags are version-pinned but not
  digest-pinned.

The next planned milestone is M6.7, Terraform Infrastructure as Code. It was
not started as part of this closure.
