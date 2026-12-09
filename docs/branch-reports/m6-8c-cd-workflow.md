# M6.8c.2: manual CD workflow — implemented and locally validated

The workflow was implemented and locally validated without AWS operations.
The operator subsequently reported successful OIDC authentication and
end-to-end temporary Fargate deployment. M6.8 is complete within that
smoke-test scope; see the [closure report](m6-8d-cicd-closure.md) for the
operator-supplied evidence and remaining limitations.

## Architecture

`workflow_dispatch` accepts `auth-only` or `deploy` and requires the
literal confirmation `CONFIRM`. Both jobs are gated to `refs/heads/main`;
the quality job runs Ruff, mypy and tests before the AWS-authenticated job.
Only that second job has `id-token: write`. Concurrency serializes runs;
job and step timeouts bound the runner. The normal end-to-end target is under
30 minutes, not a guarantee: quality has a 12-minute maximum and the deployment
job a 32-minute maximum, for up to 44 minutes plus queueing. Deployment step
timeouts total 27 minutes including checkout, leaving five minutes of job
headroom. The requested 3600-second role session outlasts the configured
deployment-job maximum; early credential revocation or runner loss can still
interrupt cleanup. External actions are pinned to full
SHAs, including AWS credentials v6.3.2. The exact immutable OIDC trust subject
requires a main-branch run without a GitHub Environment.

Auth-only obtains temporary credentials and verifies account and assumed-role
identity. It does not publish an image or launch a task. Deployment builds
linux/amd64 with an OCI revision label, pushes a run/attempt-unique immutable
tag, compares the push digest to ECR's digest, and uses that digest in a
strictly assembled task definition. It reads revision 2 to verify the family,
roles, platform, resources and log group. Terraform does not own the registered
new revision. No image or task-definition cleanup is performed.

The task uses the FARGATE capacity provider, 512 CPU units, 1024 MiB,
Linux/x86-64, Mock and S3. It disables ECS Exec, requests no EBS volume and
does not change network rules. One essential container runs
`python -m deepinvestigator.deployment_smoke` instead of the normal server
command. The normal Docker startup remains unchanged. The entrypoint launches
the API on loopback with an independent 180-second alarm, validates S3 list,
ingest and evidence metadata, then a completed Mock mission, matching report
and local checkpoint. A 180-second POSIX alarm bounds the main smoke work;
child shutdown can take up to two five-second waits and relay shutdown up to
two further seconds. Signal handling, OS scheduling and force-kill failures
mean this is not a hard external task deadline. Cleanup failure changes the
result to failure and emits a sanitized event where possible.

The subprocess's stdout is filtered to approved structured event families and
re-emitted through the existing observability sanitizer; raw stderr and
unstructured stdout are not forwarded. Correlation IDs and route templates
are validated before forwarding. The final `deployment.smoke` JSON event is
independently identifiable. The smoke does not demonstrate real LLM
reasoning, cross-task persistence or retrieval quality.

The workflow captures task ARNs, polls a bounded interval, checks the task
stop code, essential-container exit and exactly one successful smoke event in
the task's CloudWatch stream. Missing or ambiguous evidence fails the job. A
final `always()` step distinguishes a launch not attempted, an attempted
launch with unknown outcome, captured task ARNs, and verified STOPPED tasks.
An ambiguous launch fails cleanup and prints a sanitized recovery marker; it
does not claim cleanup success. AWS CLI standard retries are limited to two
attempts; task and log polling retry transient errors within step timeouts.
CloudWatch event reads are paginated with a ten-page cap and are accepted only
after a stable forward token and exactly one successful smoke event; delayed
log delivery may still cause a safe false failure.
It cannot guarantee cleanup after runner loss, cancellation or credential
expiration; the in-container deadline mitigates, but does not eliminate, an
orphaned running task. A launch response lost before its ARN is captured
also prevents automatic cleanup.

## Repository secrets and variables

Configure these values in GitHub **repository secrets**, not repository
variables. They are infrastructure identifiers, not permanent AWS access
keys; authentication uses short-lived OIDC credentials.

| Secret | Expected value |
| --- | --- |
| `AWS_ACCOUNT_ID` | Intended 12-digit AWS account ID. |
| `AWS_DEPLOY_ROLE_ARN` | ARN of the provisioned GitHub deployment role in that account. |
| `ECS_TASK_ROLE_ARN`, `ECS_EXECUTION_ROLE_ARN` | The two existing dedicated ECS role ARNs. |
| `ECS_SUBNET_ID`, `ECS_SECURITY_GROUP_ID` | Existing approved subnet and restricted security group IDs. |
| `DOCUMENT_BUCKET`, `DOCUMENT_PREFIX` | Existing read-only synthetic-document bucket and prefix; the prefix is protected because it can disclose object layout. |

These non-sensitive values remain **repository variables**:

| Variable | Expected value |
| --- | --- |
| `AWS_REGION` | `eu-north-1` |
| `ECR_REPOSITORY` | Existing application ECR repository name. |
| `ECS_CLUSTER` | Existing application cluster name. |
| `ECS_TASK_FAMILY` | Existing application task-definition family. |
| `CLOUDWATCH_LOG_GROUP` | Existing application log group name. |
| `SMOKE_EXPECTED_KEYS_JSON` | JSON array of expected synthetic PDF filenames, without paths. |
| `SMOKE_DOCUMENT` | One filename from that array. |
| `SMOKE_QUERY` | Non-sensitive synthetic query expected to return evidence from that PDF. |

Resource names are already recorded in the public configuration; use only
synthetic, non-sensitive filenames and query text. GitHub masks secrets and
the workflow also masks derived registry, image, task-definition, task ID and
log-stream identifiers before use. Masking is best-effort, not a guarantee:
runner temporary files and the registered ECS task definition still contain
some of these values in plaintext, and repository administrators and
authorized AWS principals may be able to access them. Never upload those
temporary files or print unredacted AWS responses.

Auth-only requires the region variable and account ID and deployment role ARN
secrets. First
review and merge the workflow through the approved process. To test later,
manually dispatch on main with mode `auth-only` and `CONFIRM`; a full
deployment with mode `deploy` needs separate explicit approval and a current
cost review. Do not put permanent credentials in secrets or variables.

## IAM compatibility and validation boundary

| Workflow operation | Existing role permission |
| --- | --- |
| STS caller identity | `sts:GetCallerIdentity` does not require an explicit allow. |
| ECR login, upload and digest verification | Existing token and repository-scoped ECR permissions. |
| Read/register task definition | `ecs:DescribeTaskDefinition` and family-scoped `ecs:RegisterTaskDefinition`; the latter requires Fargate-only, unprivileged, 512/1024 context keys. |
| Run task | Family-scoped `ecs:RunTask`, cluster and FARGATE provider constraints, explicit CPU/memory override, Exec false and EBS false context keys. |
| Describe/stop task | Cluster-scoped `ecs:DescribeTasks` and `ecs:StopTask`. |
| Read smoke result | Existing log-group/stream-scoped `logs:GetLogEvents`. |
| Pass roles | The two permitted ECS roles, only to ECS tasks. |

ECS RunTask has no direct `enable-ebs-volumes=false` request parameter; the
workflow omits `volumeConfigurations`. The operator-reported successful
deployment validates the IAM **positive path** for the request used in that
run. It does not expose every evaluated context key or establish exhaustive
negative-path enforcement. Missing keys in the configured conditions can deny
access; do not weaken IAM without a separate security review. GitHub OIDC role
assumption also succeeded according to the operator; token claims were not
independently inspected during documentation closure.

## Failure recovery and cost

The deployment role does not have `ecs:ListTasks`. If a launch response was
lost before the ARN was captured, an independently authorized operator must
use a suitable read-only principal to list tasks in the cluster filtered by
`startedBy=ci-<run-id>-<attempt>`, inspect the task and stop only the
identified orphan using separately authorized credentials:

```bash
aws ecs list-tasks --cluster "<cluster>" --started-by "ci-<run-id>-<attempt>"
aws ecs describe-tasks --cluster "<cluster>" --tasks "<task-arn>"
aws ecs stop-task --cluster "<cluster>" --task "<task-arn>" --reason "approved orphan cleanup"
aws ecs wait tasks-stopped --cluster "<cluster>" --tasks "<task-arn>"
```

These are recovery instructions, not executed commands. Confirm the task
identity and authorization before stopping it. Independently inspect billing,
logs and image retention; failed runs can leave a registered revision or
published ECR image. Fargate, public IPv4, ECR and CloudWatch can incur cost.
Timeouts, concurrency and IAM scope are not hard spending caps. The role can
publish arbitrary images, stop other cluster tasks, and use the ECS task role's
S3 permissions indirectly. Main-branch trust does not enforce manual dispatch
or restrict a workflow filename. The public API lacks TLS/authentication;
the smoke test does not require runner access to its network endpoint.

## RunTask diagnostic correction

The operator reported that GitHub Actions run 48306801951 authenticated via
OIDC, published the image and registered task-definition revision 3, then the
RunTask CLI invocation failed. Cleanup reported an unknown outcome. Operator
checks found no running tasks and no tasks with that run's `startedBy` value.
CloudTrail recorded registration at 13:57:04 CET on December 9, 2026, but the
operator found no corresponding RunTask event about 41 minutes later. These
are operator-reported observations, not independently queried here; absence
of an event alone does not establish a cause or prove no task exists.

The workflow used `--no-enable-execute-command`, which is not the documented
AWS CLI RunTask option. AWS CLI 2.43.1 offline skeleton validation rejected
that exact option with exit code 252 and an unknown-option diagnostic. The
correct documented negative flag is `--disable-execute-command`; it is now
used without changing the intended disabled ECS Exec setting. The exact live
stderr was previously discarded, so this is a confirmed client-side defect
and a strong explanation of the observed failure, not proof of the precise
live error.

Synthetic offline tests exercise the command's capacity-provider strategy,
count, cluster, task-definition, networking JSON, CPU/memory override,
started-by and client-token arguments, negative flag, and malformed JSON
control. The CLI's `--generate-cli-skeleton output` does not send an API
request. On the local CLI version the corrected command proceeds past option
and input parsing but its generated *output* example fails validation in
unrelated GPU-sharing fields; therefore skeleton completion cannot be claimed.
The tests also accept successful skeleton generation on versions without that
defect. This is not a test of IAM authorization, service-side validation,
task placement or CloudTrail delivery.

RunTask stderr is captured under the runner temporary directory with restrictive
permissions and never printed. A local sanitizer emits only fixed categories,
allowlisted error codes and fixed descriptions: client validation, client
configuration, an allowlisted service rejection, another service error, or
an ambiguous failure. Unknown error text and identifiers are not emitted.
Regardless of category, a nonzero RunTask invocation retains the existing
conservative unknown-outcome cleanup behavior. The diagnostic file is not
uploaded as an artifact.

The local correction checks passed: actionlint 1.7.12, focused Ruff lint and
formatting, and **12 focused tests**, including synthetic CLI skeleton parsing,
sanitizer redaction and stubbed cleanup outcomes. No AWS API, IAM change, task
launch or GitHub workflow dispatch was performed. A full application suite
was not rerun for this focused diagnostics change.

References: [AWS CLI RunTask syntax and skeleton behavior](https://docs.aws.amazon.com/cli/latest/reference/ecs/run-task.html)
and [AWS CLI return codes](https://docs.aws.amazon.com/cli/latest/userguide/cli-usage-returncodes.html).

## Validation

The final candidate passed Ruff lint and exact LF formatting, mypy and the
full pytest suite in an isolated Windows checkout: **142 passed, 1 skipped,
2 warnings**. The skipped test is Linux-only; a separate network-disabled
Linux container test confirmed that a one-second POSIX alarm interrupts
blocking work. The actual 180-second deadline was not exercised end to end.
The warnings were upstream Starlette deprecations.

Actionlint 1.7.12 passed. A linux/amd64 image built locally, the entrypoint
failed safely without S3 configuration under `--network none`, and a separate
network-disabled Linux container verified relay of actual HTTP and successful
mission-persistence events without leaking a synthetic objective sentinel.
The corrected image also passed the normal Mock/local health and mission smoke.
Its full S3-success path remains tested only with mocked in-process HTTP
responses, not a Dockerized S3 integration. Test containers were removed;
no image was published.

Git diff and targeted sensitive-pattern checks passed. Following the secret
context hardening, actionlint, static secret-context and mask-order checks,
and cleanup-shell checks with stubbed AWS/JQ calls passed. The cleanup checks
cover not attempted, ambiguous launch, verified STOPPED and failure to verify.
They do not test real JQ semantics, launch/polling behavior or AWS retries.
The Python suite counts above predate the workflow-only security hardening and
RunTask diagnostics; the full suite was not rerun for those changes. Actionlint
does not prove shell, IAM or AWS API compatibility. The later operator-reported
successful positive-path deployment and cleanup are recorded in the
[closure report](m6-8d-cicd-closure.md); exhaustive negative-path IAM
enforcement, real LLM inference and cleanup in all failure scenarios remain
unverified.
