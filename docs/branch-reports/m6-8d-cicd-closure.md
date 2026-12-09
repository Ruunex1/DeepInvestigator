# M6.8d: CI/CD milestone closure

## Evidence and scope

M6.8 is complete within the controlled CI/CD smoke-test scope described here.
The results below were supplied by the human operator; they were not
independently queried during this documentation task. PR #5 was reported
merged with 6/6 checks passing. The successful deployment source was commit
`1631c4c7e9eca4a740c0ec34df30133e1a338b9c`; the RunTask correction was
`dc89d0d`. Local `main` and the recorded `origin/main` both pointed to
that source commit when this branch was created.

On December 9, 2026, [Manual deployment #4](https://github.com/Ruunex1/DeepInvestigator/actions/runs/48319512252)
completed successfully. The reported job duration was 93 seconds. This is a
single temporary development smoke test, not a production deployment or
benchmark.

## Validated path and deployment history

The CI path runs Python quality/tests, Docker validation and backend-free
Terraform checks. CD is manually dispatched from main with an explicit
confirmation gate. GitHub OIDC assumes the dedicated AWS role using temporary
credentials, without permanent AWS keys. The workflow builds linux/amd64,
publishes a unique immutable ECR tag, verifies its digest and registers a
task-definition revision referencing that digest. One temporary Fargate task
runs the Mock/S3 smoke entrypoint. CloudWatch output is checked for its
success marker; cleanup requests and verifies task termination.

1. **Authentication-only:** OIDC validation succeeded.
2. **First deployment:** RunTask failed. The unsupported
   `--no-enable-execute-command` option was independently reproduced offline
   with CLI exit code 252 and corrected to `--disable-execute-command`.
   The original live stderr was unavailable, so the exact live error is not
   independently established. Sanitized diagnostics were added.
3. **Second deployment:** Fargate launched, but the smoke test failed at
   document-list validation. CloudWatch recorded a failure marker at stage
   `list`; the container exited 1 and cleanup succeeded.
4. **Third deployment:** after correcting the expected document filenames in
   the GitHub repository variable, the complete smoke test succeeded. Manuals
   B and C were revision 2, not revision 1. No application or IAM change was
   needed for that correction.

## Successful application smoke

| Observation | Operator-reported result |
| --- | --- |
| Health and S3 listing | Both HTTP 200; expected document validation passed |
| PDF ingestion | Successful; 14 chunks, `S3DocumentStorage` |
| Retrieval | `hashing-dense-v1`; top-k 2, two results |
| Mission and report | Creation HTTP 202; mission and report retrieval HTTP 200 |
| Execution | `mock` / `mock-model`; completed, 8 steps, 1 tool call, 0 retries |
| Persistence and citations | Checkpoint persistence and citation verification reported success |
| Evidence and findings | Zero each, as expected for this Mock mission |

Retrieval and the Mock mission were separate test paths: the mission did not
consume the retrieved evidence. Mock execution is not real generative LLM
inference; zero findings do not establish citation quality.

## Task, cleanup and observations

The reported run used `eu-north-1`, task-definition revision 5, Fargate
platform 1.4.0, 512 CPU units (0.5 vCPU) and 1024 MiB memory. The task ended
`STOPPED` with stop code `EssentialContainerExited` and container exit code
0. Automated cleanup verified termination; the operator independently reported
zero running ECS tasks. The retrieved CloudWatch log output contained exactly
one `deployment.smoke` success marker. This does not claim that cleanup is
guaranteed if a runner is lost or credentials are revoked.

| Single-run application observation | Duration |
| --- | ---: |
| First health request | 1.600 ms |
| S3 listing request | 72.099 ms |
| Document ingestion operation | 61.911 ms |
| Internal retrieval | 0.309 ms |
| Retrieval HTTP request | 1.449 ms |
| Mission execution | 4 ms |
| Report retrieval request | 0.623 ms |

| ECS lifecycle observation | Duration |
| --- | ---: |
| Total lifecycle | 49.553 s |
| Initial provisioning | 15.497 s |
| Image pull | 2.613 s |
| Post-pull startup | 1.039 s |
| Started-to-stopping interval | 16.906 s |
| Shutdown | 13.498 s |
| Pull-started-to-stopped interval | 34.056 s |

These are observed single-run timings, not production load, latency,
availability or scalability benchmarks.

## Indicative cost

Using **previously assumed, not independently revalidated** Stockholm rates of
USD 0.04450/vCPU-hour, USD 0.00490/GiB-hour and USD 0.005/public-IPv4-hour,
and the 60-second Fargate Linux minimum billing duration:

| Component | Indicative estimate |
| --- | ---: |
| Fargate compute | USD 0.000453 |
| Public IPv4 for 60 seconds | USD 0.000083 |
| Combined | USD 0.000536 |

This is not an actual AWS billing measurement. It excludes storage, logs,
transfer and prior attempts. The operator-approved USD 0.10 indicative test
budget was not an enforced spending cap.

## Remaining limitations and next work

- Bedrock live inference remains blocked and unvalidated.
- Checkpoints reside on ephemeral Fargate storage; cross-task durability was
  not demonstrated. The AWS log environment field still reports `local`.
- The task is temporary, not a persistent production service. No production
  load, availability or scalability benchmark was performed.
- IAM positive-path authorization is validated for the successful run;
  exhaustive negative-path enforcement is not. Runtime limits, concurrency
  and budgets do not provide a hard spending cap.
- Cleanup is best effort under runner loss, cancellation or credential
  revocation; the [CD workflow report](m6-8c-cd-workflow.md) retains recovery
  instructions and security limitations.
- Actual AWS billing is unavailable. Revalidate current pricing and eligibility
  before future deployment; revisit durable storage, task-definition ownership,
  authentication/TLS and controlled failure-path validation separately.
