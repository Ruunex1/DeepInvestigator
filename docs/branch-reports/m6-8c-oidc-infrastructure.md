# M6.8c.1: provisioned GitHub OIDC infrastructure

## Status and flow

The human operator reports that the reviewed infrastructure was provisioned on
December 8, 2026. A future
GitHub Actions job with `id-token: write` requests a short-lived OIDC token.
AWS STS checks its issuer, audience and subject against the account's OIDC
provider and IAM role trust policy, then issues temporary role credentials.
The provider uses `https://token.actions.githubusercontent.com`
and audience `sts.amazonaws.com`; the role allows only
`sts:AssumeRoleWithWebIdentity` with exact `StringEquals` on that audience
and `repo:Ruunex1@77333365/DeepInvestigator@1479121182:ref:refs/heads/main`.

No certificate thumbprint is hardcoded. AWS uses trusted root CAs for GitHub
and can fall back to configured or IAM-retrieved thumbprints; the selected
provider supports omitting the list. See [AWS OIDC guidance](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html)
and the [locked provider documentation](https://registry.terraform.io/providers/hashicorp/aws/6.66.0/docs/resources/iam_openid_connect_provider).

The user verified GitHub repository settings and public metadata showing that
immutable subject claims are enabled for this repository. The exact branch
subject therefore includes the public owner and repository IDs; no GitHub
Environment is assumed. The actual issued token claims and live AWS role
assumption remain untested. Verify the claims safely without printing the
token and review any mismatch before a deployment. See
[GitHub OIDC reference](https://docs.github.com/en/actions/reference/security/oidc)
and [AWS OIDC configuration](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws).

The trust condition does not enforce manual dispatch, select a specific
workflow file, or impose deployment approval. Any qualifying main-branch job
with permission to request an ID token can attempt assumption. Protect main,
workflow changes and repository administration; consider an environment and
its changed subject and approval semantics in a separately reviewed design.

## Deployment permission matrix

| Purpose | Actions | Resource and limitation |
| --- | --- | --- |
| Registry login | `ecr:GetAuthorizationToken` | `*`: ECR does not support a repository resource for this action. The token can authenticate to registries; other operations remain separately authorized. |
| Publish and verify digest | `ecr:BatchCheckLayerAvailability`, `BatchGetImage`, `CompleteLayerUpload`, `DescribeImages`, `InitiateLayerUpload`, `PutImage`, `UploadLayerPart` | Existing application repository ARN. Existing immutable tags require unique tags; record and deploy by digest. |
| Inspect task definition | `ecs:DescribeTaskDefinition` | `*`: ECS does not support resource-level restrictions for this action. |
| Register task definition | `ecs:RegisterTaskDefinition` | Existing family ARN with `:*` for new revision numbers. Requires Fargate-only compatibility, unprivileged containers and 512 CPU units / 1024 MiB memory. No ECS service management or deregistration. |
| Start temporary task | `ecs:RunTask` | Same family/revision wildcard and exact cluster; requires FARGATE capacity provider, 512 CPU units / 1024 MiB memory, ECS Exec disabled and no ECS-managed EBS volumes. |
| Inspect and stop tasks | `ecs:DescribeTasks`, `ecs:StopTask` | Task ARNs within the existing cluster and exact `ecs:cluster` condition; task IDs require a wildcard. This is **not** restricted to tasks launched by a particular workflow run. |
| Read logs | `logs:DescribeLogStreams`, `logs:FilterLogEvents`, `logs:GetLogEvents` | Existing log group and its stream wildcard; this permits reading other events in that group. |
| Pass roles | `iam:PassRole` | Only the two existing execution/task role ARNs, with `iam:PassedToService = ecs-tasks.amazonaws.com`. |

Resource and condition support was checked against the official authorization
references for [ECR](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecr.html),
[ECS](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecs.html),
[CloudWatch Logs](https://docs.aws.amazon.com/service-authorization/latest/reference/list_logs.html)
and [IAM](https://docs.aws.amazon.com/service-authorization/latest/reference/list_iam.html).
No direct S3, Bedrock, IAM administration, ECS service creation, Terraform
infrastructure administration or permanent access-key creation is granted.

### Condition semantics and future request requirements

The ECS service authorization reference lists `ecs:task-cpu` and
`ecs:task-memory` as Numeric, in CPU units (1024 = 1 vCPU) and MiB
respectively, so both actions use `NumericEquals` on 512 and 1024.
`ecs:privileged`, `ecs:enable-execute-command` and
`ecs:enable-ebs-volumes` are documented as String keys; their relevant
actions use `StringEquals` with the string `"false"`. `ecs:privileged`
and `ecs:compute-compatibility` are not listed for RunTask; Exec, EBS and
capacity-provider keys are not listed for RegisterTaskDefinition.

The registration request's `ecs:compute-compatibility` is an ArrayOfString.
It must be present and all values must equal `FARGATE` via
`ForAllValues:StringEquals` plus `Null = false`. The RunTask request's
`ecs:capacity-provider` is an ArrayOfARN: all values must match the
account's regional FARGATE provider ARN and the key must be present, using
`ForAllValues:ArnEquals` plus `Null = false`. FARGATE_SPOT is intentionally
not allowed. A `launchType=FARGATE` call without a capacity-provider context
key can be denied; the planned workflow should supply a FARGATE capacity
provider strategy explicitly.

These are positive conditions on Allow statements. A missing numeric or string
context key causes that condition not to match; the multivalued presence
checks prevent the usual vacuous `ForAllValues` match when a key is absent.
The deployment role has no other policy here that allows these actions. These
restrictions are not explicit denies against permissions from other policies,
which must also be reviewed. Actual ECS context-key population, including
omitted optional fields and task-level override values, has not been tested.
The future workflow should specify the intended values explicitly, and test
both permitted and rejected cases after separate approval. If AWS omits a
required key even for a safe request, it will fail closed; do not add
`IfExists` merely to make it work without security review.

For CloudWatch, `DescribeLogStreams` and `FilterLogEvents` use the log-group
ARN, and `GetLogEvents` uses that ARN followed by `:log-stream:*`. The
locked AWS provider documents that `aws_cloudwatch_log_group.application.arn`
has any API-added trailing `:*` removed. These forms match the
[CloudWatch Logs authorization resource types](https://docs.aws.amazon.com/service-authorization/latest/reference/list_logs.html)
and [provider attribute documentation](https://registry.terraform.io/providers/hashicorp/aws/6.66.0/docs/resources/cloudwatch_log_group).
Live authorization remains untested.

## Security and operational limitations

Passing the existing application task role is an **indirect path to its S3
read permissions**: a principal able to register and run altered task
definitions or commands may access and exfiltrate data through the task. The
role can also publish arbitrary images to the repository, register revisions
within the family subject to the above conditions, and stop other tasks in the
cluster. CPU and memory conditions do not impose a total spending limit or
task lifetime. IAM does not enforce an approved image digest, approved
command, task count, deployment budget or manual trigger here. Protect the main branch and require
review before any deployment; do not treat these controls as a hard cost cap.

The later workflow must use unique immutable tags and verified digests, bound
task runtime and polling, validate Mock/S3 results and log events, and clean
up the specific task on success, failure and cancellation where possible.
Runner loss can defeat cleanup, so define orphan detection and manual recovery.
The existing security group is IP-restricted; do not assume hosted runners can
access the API or widen ingress automatically. An in-task loopback smoke test
is a future design option. Task-definition revision 2 remains a data source;
revisit declarative ownership and revision lifecycle before CI/CD.

AWS Free Plan eligibility, remaining credit, quotas, organization policies,
SCPs and actual permission behavior have not been independently validated.
No live role assumption, publication or task execution was attempted. IAM
creation and future workloads need separate approval and a current cost
review; Free Plan and budgets are not hard spending caps.

## Provisioning and validation

The protected existing state and private variables were used for a refreshed
read-only plan with native temporary AWS CLI credentials. The sanitized result
was **4 to add, 0 to change, 0 to destroy**, detailed exit code **2**, with no
output-only changes: one OIDC provider, one deployment role, one managed
policy and one attachment. The human operator subsequently reports an apply
of a saved plan with **4 added, 0 changed, 0 destroyed**, successful creation
and attachment of the four resources, and live IAM trust-policy confirmation
of the exact immutable subject and audience. The operator reports a subsequent
refreshed no-change plan with detailed exit code **0**. Those live outcomes
are user-reported; they were not independently queried during documentation
closure.

Local state inspection during closure independently counted **20 managed
resource instances and three data sources**, including the four expected OIDC
addresses. Terraform formatting and validation passed. Provisioning and
state convergence do not demonstrate actual GitHub OIDC token issuance,
role assumption, deployment policy behavior or ECS task authorization; all
remain untested. The deprecated `-state` CLI flag warning remains.

The assistant did not repeat the apply, import or destroy, and did not deploy
or implement a CD workflow. Any later AWS modification requires separate
authorization.
