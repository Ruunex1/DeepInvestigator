# M6.5: manual ECS Fargate deployment and validation

## Evidence and scope

This report records developer-supplied manual results; no AWS API calls were
made during documentation. Both smoke tests passed the reported 13 application
acceptance criteria and stopped with exit code 0, no running tasks and confirmed
ENI deletion. This closes the manual M6.5 smoke-test milestone, not the broader
production deployment or verified infrastructure teardown.

## Architecture

One standalone Fargate task ran in `eu-north-1`, cluster `deepinvestigator-dev`,
task definition `deepinvestigator:1`: Linux/X86_64 platform 1.4.0, 512 CPU
units, 1024 MiB memory, 20 GiB ephemeral storage, `awsvpc`, one essential
container and one Uvicorn worker on port 8000. There is no permanent service,
load balancer, NAT gateway, database or persistent volume. A temporary public
IPv4 and dedicated security group allowed TCP 8000 only from the developer's
current public IPv4 /32; outbound HTTPS used TCP 443. ECS Exec and Container
Insights were disabled. CloudWatch log group `/ecs/deepinvestigator` has a
reported seven-day retention.

```mermaid
flowchart LR
    client[Developer IP /32] -->|HTTP 8000| task[Fargate task: Mock API]
    agent[ECS agent] -->|Execution role| ecr[Private ECR image]
    agent -->|Execution role| logs[CloudWatch Logs]
    task -->|Task role: ListBucket and GetObject| s3[Private S3 manuals]
```

Both launches used ECR digest
`sha256:e1a7b0bcd5df2d48b46020bce6d3967595692c53949bd36afeb072d31b7d53e3`
(compressed size 83,741,118 bytes). The image was built before packaging
commit `ff74327` while unrelated working-tree changes existed. Exact Git-to-image
provenance is unverified; a clean reproducible build and provenance verification
remain follow-up work.

## IAM observations

The execution role `deepinvestigator-ecs-execution-role` with
`DeepInvestigatorECSExecutionPolicy` was validated for ECR authentication and
image pull, plus CloudWatch log-stream creation and delivery. The task role
`deepinvestigator-ecs-task-role` with `DeepInvestigatorS3ReadOnlyPolicy` was
validated for S3 ListBucket and GetObject under `documents/manuals/`. Both
use ECS task service trust with SourceAccount and SourceArn restrictions.

An isolated custom-policy simulation produced 18/18 expected decisions,
including write/delete and out-of-prefix restrictions; these were **not**
runtime negative authorization tests. Principal simulation previously returned
explicitDeny with AllowedByOrganizations=false even for an operator whose real
API calls succeeded. The cause remains unresolved. Neither smoke test required
an IAM permission expansion.

## Smoke-test results

Times are UTC+01:00 on the respective dates. The durations and results below
are supplied observations, not independently remeasured here.

| Event | Infrastructure, 2026-12-03 | Application, 2026-12-04 |
| --- | --- | --- |
| Created | 16:21:42.497 | 14:08:00.703 |
| Pull started / completed | 16:21:57.143 / 16:22:00.757 | 14:08:11.033 / 14:08:15.615 |
| Task started | 16:22:01.160 | 14:08:15.727 |
| Stop requested / stopped | 16:24:56.321 / 16:25:33.363 | 14:13:28.228 / 14:14:03.691 |
| Pull / startup | 3.614 / 18.663 s | 4.582 / 15.024 s |
| Running before stop / shutdown | 175.161 / 37.042 s | 312.501 / 35.463 s |
| Full lifecycle | 230.866 s | 362.988 s |
| Result | PASS | PASS |

Test 1 confirmed image pull by digest, RUNNING and HEALTHY task/container,
external health HTTP 200, Uvicorn and access logs, STOPPED status, exit 0,
zero remaining running tasks and ENI deletion.

Test 2 returned HTTP 200 for health, docs, OpenAPI, S3 listing, ingestion,
retrieval, mission lookup and report; mission submission returned HTTP 202.
CloudWatch received startup and access logs with no observed application
exceptions or HTTP 4xx/5xx in the supplied logs. Shutdown again reached STOPPED,
exit 0, zero running tasks, and ENI deletion (`InvalidNetworkInterfaceID.NotFound`).

| Application check | Reported observation |
| --- | --- |
| S3 list | Three PDFs: A 35,799; B 34,841; C 34,611 bytes; total 105,251; expected S3 references |
| Manual A ingest | HTTP 200; ID `714273f8d4cd661735b8ba47`; SHA-256 `714273f8d4cd661735b8ba4708669bad484fc55204584f1defd6ce6f439c2d24`; 14 chunks; `indexed`; expected S3 URI |
| `temperature limit`, top 2 | Page 4, `02a0b4c2f7d6baacd377648c`, 0.2031856384435789; page 5, `cf0e78b2d103604a157dffb3`, 0.1995570315713218; IDs, sources and rounded scores matched reference |
| Mock mission | HTTP 202; retrieval/report HTTP 200; completed, complete, `mock` / `mock-model`, `end_turn`, successful `echo_objective`; no errors |
| Mock budget | 8/10 steps, 1/10 tool calls, 20/1000 mock tokens, 0 retries; inference latency 0 ms; application elapsed 4 ms |

The synthetic objective was “Inspect a simulated conveyor alignment issue.”
The report summary was “Mock investigation completed after controlled tool
execution.” Empty findings and evidence are expected: the default mission does
not invoke RAG. This is not an evidence-backed agentic RAG or live LLM test.
Page 5 appeared more directly relevant to the temperature limit but page 4
scored slightly higher: this is a future ranking improvement opportunity, not
a deployment failure or an overall retrieval-quality benchmark.

Across two launches, mean startup was 16.8435 s, mean pull 4.098 s, mean
shutdown 36.2525 s and combined lifecycle 593.854 s. Two observations are not a
statistically representative performance benchmark. Using the previously
assumed $0.03215/hour for Fargate and public IPv4 gives indicative estimates
of $0.00206, $0.00324 and $0.00530 combined. The rate was not independently
revalidated for this closure; these are not verified billing charges and do
not establish credit consumption.

## Reproducible manual procedure (Windows CMD)

The following is a template for an explicitly approved future smoke test, not
an action performed during this documentation task. Before running it, verify
the task definition, roles, digest, subnet, /32 security-group rule and costs.
Replace placeholders with values from your environment; never commit them.
Use only synthetic objectives. The API has neither authentication nor TLS.

```cmd
set "TASK_ID=<TASK_ID>"
set "PUBLIC_IP=<TASK_PUBLIC_IP>"
set "API_BASE=http://%PUBLIC_IP%:8000"
```

Launch one standalone Fargate task from the existing task definition in the
ECS console with the approved subnet, security group and public IP; record its
new task ID and address in the placeholders above. Then, at an interactive CMD
prompt (use `%%20` instead of `%20` in a batch file):

```cmd
curl.exe -i --max-time 10 "%API_BASE%/health"
curl.exe -i --max-time 20 "%API_BASE%/v1/documents/storage"
curl.exe -i --max-time 30 -X POST "%API_BASE%/v1/documents/storage/manual_A_rev2.pdf"
curl.exe -i --max-time 15 "%API_BASE%/v1/documents/search?query=temperature%20limit&limit=2"
curl.exe -i --max-time 30 -X POST "%API_BASE%/v1/missions" -H "Content-Type: application/json" -d "{\"objective\":\"Inspect a simulated conveyor alignment issue.\"}"
```

Copy the returned mission UUID into `MISSION_ID`, then inspect its result and
logs. Do not share logs containing account identifiers or sensitive data.

```cmd
set "MISSION_ID=<MISSION_ID>"
curl.exe -i "%API_BASE%/v1/missions/%MISSION_ID%"
curl.exe -i "%API_BASE%/v1/missions/%MISSION_ID%/report"
aws logs tail /ecs/deepinvestigator --region eu-north-1 --since 15m
aws ecs stop-task --region eu-north-1 --cluster deepinvestigator-dev --task "%TASK_ID%" --reason "Approved smoke test complete"
aws ecs wait tasks-stopped --region eu-north-1 --cluster deepinvestigator-dev --tasks "%TASK_ID%"
aws ecs describe-tasks --region eu-north-1 --cluster deepinvestigator-dev --tasks "%TASK_ID%" --query "tasks[0].{status:lastStatus,containers:containers[].{status:lastStatus,exitCode:exitCode}}" --output json
aws ecs list-tasks --region eu-north-1 --cluster deepinvestigator-dev --desired-status RUNNING --output json
```

Confirm the specific task's ENI deletion in the console after stopping; verify
no unintended tasks remain. Inspect billing later. Stop a running test task even
if an earlier application check fails. Stopping does not remove persistent AWS
resources or their potential charges.

## Remaining limitations and resources

Bedrock live integration remains blocked by AWS authorization; the deployed
workflow uses Mock. RAG and agent workflows were validated separately. The RAG
index is process-local and in memory; checkpoints use ephemeral task storage.
Durable checkpoint recovery across task replacements was not tested. No load
testing, autoscaling or production availability validation was performed.
Task-level tags were not propagated in either smoke test. The API has no
authentication or TLS; this is a development smoke-test deployment only.
The Organizations principal-simulation discrepancy and image provenance remain
unresolved. Existing evaluation limitations continue to apply.

The user reports the cluster, task definition, IAM roles/policies, security
group, CloudWatch log group, ECR repository/image and S3 bucket/documents remain
available for later work. Their continued state was not queried during this
documentation task; retained logs and images may incur costs. M6.3b remains
blocked pending AWS Support, and M6.6 has not started.
