# M6.7a: Terraform infrastructure audit and migration strategy

## Evidence and scope

This report preserves the completed read-only audit. The developer reports
Terraform 1.17.2 `windows_amd64` is installed and that local exercises passed:
init, fmt, validate, plan, saved plans, apply, state inspection, outputs,
idempotence, in-place updates and destruction. These results were not rerun or
independently verified during this documentation task. No Terraform operations
or AWS calls were performed in the audit or documentation closure.

The documented AWS environment is in `eu-north-1`: private S3 manuals and
security settings, private ECR with immutable tags, ECS execution/task IAM
roles and policies, default VPC/public subnets, a restricted ECS security
group, a seven-day CloudWatch log group, an ECS cluster and task definition
revision 2 with a digest-pinned image. The reported deployment uses Mock and S3,
with no continuously running task; live Bedrock remains blocked. See the
[Fargate report](m6-5-ecs-fargate.md) and [CloudWatch report](m6-6-cloudwatch-observability.md).
These are documented/user-reported facts, not a current live inventory.

## Migration strategy and resource mapping

Adopt dedicated application resources incrementally, with local state and a
reviewed no-infrastructure-change plan. Reference shared/default networking and
the tested task-definition revision rather than taking ownership initially.
Inspect actual settings and ownership through a separately approved read-only
AWS inventory before writing or importing resource configuration.

| Resource | Proposed treatment | Import identifier / condition |
| --- | --- | --- |
| S3 document bucket | `aws_s3_bucket`, candidate import with protection | Bucket name; leave document objects unmanaged. |
| Bucket public-access block | `aws_s3_bucket_public_access_block`, import if confirmed | Bucket name; preserve actual values. |
| Bucket encryption, versioning, ownership controls and policy | Separate AWS provider resources only if confirmed and deliberately in scope | Usually bucket-based IDs; verify the selected provider version's exact import requirements. Do not invent controls. |
| ECR repository | `aws_ecr_repository`, candidate import | Repository name; preserve immutability, encryption, scanning, policies and images. |
| ECS execution and application roles | Two `aws_iam_role` resources | Role names; mirror actual trust policies and conditions. |
| IAM policies | `aws_iam_policy` for customer-managed policies, or `aws_iam_role_policy` for confirmed inline policies | Policy ARN for managed policies; `role-name:policy-name` for inline policies. Verify actual type. |
| IAM managed-policy attachments | Individual `aws_iam_role_policy_attachment` resources | `role-name/policy-ARN`; avoid conflicting exclusive attachment management. |
| Default VPC and subnets | AWS VPC/subnet data sources | Reference verified IDs or constrained filters; do not import/manage shared defaults. |
| Dedicated security group and rules | Candidate `aws_security_group` plus separate ingress/egress rule resources | Security-group ID and individual `sgr-...` rule IDs; choose one rule-management style and inspect all rules first. |
| CloudWatch log group | `aws_cloudwatch_log_group`, candidate import | Log-group name; mirror retention, encryption, class and tags. |
| ECS cluster | `aws_ecs_cluster`, candidate import | Cluster name; preserve actual cluster settings. |
| Task definition revision 2 | `aws_ecs_task_definition` data source first, pinned to family and revision | If later adopted as a resource, import the full revision-specific ARN only after separate review. |
| ECR images, S3 documents, task ENIs, stopped tasks and log streams | Exclude | Reference the image by digest; do not import or rewrite transient resources or data objects. |
| NAT gateway, load balancer, ECS service, database | Exclude | Not needed for the documented standalone smoke-test architecture. |

Import syntax and schemas must be checked against the exact locked provider
version. Useful references: [S3 public-access block](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/s3_bucket_public_access_block),
[IAM role-policy attachment](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/iam_role_policy_attachment),
[security-group ingress rule](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/vpc_security_group_ingress_rule),
and [ECS task definition](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/ecs_task_definition).

## Task-definition and drift risks

An ECS task definition is revisioned: changing container JSON, image digest,
environment, roles, logging, health checks or resource settings can register a
new revision or cause replacement/deregistration. The first migration should
reference revision 2 as a data source; later ownership requires explicit review
of provider `skip_destroy` and `track_latest` semantics and the resulting plan.
The AWS log environment was reported as `local`; changing it to `dev` is a
separate intended deployment change, not part of a no-change import.

Before adoption, compare live S3 access controls, encryption/KMS, versioning,
policies, lifecycle and tags; ECR mutability, encryption, scanning and deletion
settings; IAM trust, boundaries, policy versions and attachments; every ingress
and egress rule and description; log-group retention/class/encryption; and ECS
cluster/task settings. Provider defaults, JSON normalization and default tags
can produce drift. Do not apply a proposed update, replacement, attachment
removal or security-rule change merely to make a plan look clean. The previously
reported Organizations principal-simulation discrepancy remains unresolved.

## Version, state and credential strategy

Use the reported Terraform 1.17.2 as the initial tested CLI candidate; verify
the actual local executable in M6.7b. Declare a compatible Terraform constraint,
choose and test a narrowly constrained AWS provider 6.x release, and commit
the generated `.terraform.lock.hcl` after reviewing version and checksums.
Exact provider compatibility remains unverified until local validation.

For this single-developer learning project, initially use the local backend on
an encrypted disk with restrictive Windows permissions and an encrypted backup.
Do not commit `.terraform/`, `*.tfstate`, `*.tfstate.*`, saved plans, real
`*.tfvars`/`*.tfvars.json`, crash logs, `.env`, AWS configuration or credentials.
Permit a non-secret `terraform.tfvars.example` and track `.terraform.lock.hcl`.
State and saved plans can contain sensitive values and identifiers even when
terminal output is redacted. A future remote backend needs a separate reviewed
decision covering encryption, access control, versioning, locking, backup and
cost; do not assume the document bucket is suitable for state.

Use the AWS provider's standard credential chain and temporary credentials, not
permanent keys or secrets in Terraform files. Direct compatibility between the
selected provider version and the existing AWS CLI `aws login` session has not
been established. The prior ECR helper issue suggests a compatibility concern,
not a proven Terraform defect. If direct discovery fails, a separately approved
read-only preflight can evaluate a short-lived shell export or a tested
`credential_process` bridge; never print credential values, and account for
expiration and cleanup.

## Safeguards and import order

Use `prevent_destroy` for critical adopted resources where appropriate, keep
S3 `force_destroy` and ECR `force_delete` false, restrict local state access,
back up state and inspect every plan. These are layered safeguards, not absolute
protection: removing a resource block also removes its lifecycle rule. Never
use `terraform destroy` on the imported project as a learning exercise.

After explicit approval for live inspection and state operations:

1. Inventory account, region, resource IDs, all settings and dependencies with
   read-only AWS inspection; keep sensitive identifiers in a restricted note.
2. Select/lock versions, establish local state/ignore rules and mirror observed
   configuration. Reference the default VPC, subnets and exact task revision.
3. Import individually: bucket and verified bucket controls; ECR; IAM policies
   and roles; individual attachments; dedicated security group and rules;
   log group; ECS cluster. Bind each remote object to only one state address.
4. Inspect state and a refreshed plan after each import. Resolve configuration
   mismatches through review, not automatic apply. Imports mutate Terraform
   state and require explicit authorization even if AWS objects are unchanged.
5. Acceptance: a final refreshed plan for the adopted scope proposes **zero
   creates, updates, replacements, deletions, security-policy changes or task
   definition revision changes**. Review import actions separately from that
   subsequent no-change plan. Any drift correction requires separate approval.

## M6.7b proposed scope

Prepare local configuration, version constraints, Terraform ignore rules and
import documentation, then run local formatting and configuration validation.
A simple `infra/terraform/` root can contain `versions.tf`, `providers.tf`,
`data.tf`, `s3.tf`, `ecr.tf`, `iam.tf`, `security.tf`, `cloudwatch.tf`,
`ecs.tf`, `variables.tf`, `outputs.tf`, a non-secret example tfvars file and
the provider lock file. Create files only when needed. No import, apply, AWS
resource creation, IAM changes, NAT gateway, load balancer or ECS service is
authorized by this audit. Live inventory, state imports and any future apply
require separate approval.
