# M6.7b Terraform implementation

The read-only inventory used temporary credentials and an assumed role in the
intended region. Identity was obtained; the account value is deliberately not
recorded here. The AWS provider is guarded by a privately supplied expected
account ID. Inventory is a point-in-time observation, not an assurance of
future state.

## Inventory

- S3: AES256 default encryption, bucket key enabled, SSE-C blocked, all four
  public-access blocks enabled, bucket-owner-enforced ownership. Versioning
  was never enabled; bucket policy, lifecycle configuration and tags were
  explicitly absent.
- ECR: immutable tags, AES256 encryption, scan-on-push disabled; repository
  policy, lifecycle policy and tags were explicitly absent.
- IAM: two dedicated roles, each with a scoped ECS-task trust condition and
  one distinct customer-managed policy attachment. No inline policies or
  permissions boundaries were returned; both customer policies have no tags.
- Network: default VPC and three default subnets; the dedicated security group
  has one developer IPv4 /32 TCP ingress rule and one HTTPS egress rule.
- CloudWatch: standard log group, seven-day retention and observed tags.
- ECS: cluster with Container Insights disabled, default exec logging and
  observed tags; Fargate and Fargate Spot capacity providers are associated,
  with no default strategy. No tasks or services were running at inspection.
  Active task-definition revision 2 uses Mock, S3, digest-pinned ECR image,
  awslogs, Fargate Linux x86-64, 512 CPU units and 1024 MiB memory.

These are API observations, not a live Terraform plan. The intended account
must be independently confirmed before provider authentication or import.

## Scope and safeguards

Sixteen managed resource declarations cover the bucket and three controls,
repository, two roles, two policies, two attachments, security group and two
rules, log group and cluster. Three data sources reference shared default
networking and task definition revision 2. Objects, images, task instances,
ENIs, capacity-provider associations and shared networking are excluded.
See the [import guide](../../infra/terraform/IMPORT.md) for the mapping and
[Terraform README](../../infra/terraform/README.md) for protections and their
limits. The local-only variable file must reproduce the existing CIDR.

Terraform 1.17.2 and AWS provider 6.66.0 were selected. Local initialization
with the local backend, recursive formatting, formatting check and validation
passed. The HashiCorp-signed provider lock includes Windows AMD64 and Linux
AMD64 checksums. The version-specific provider documentation was checked for
S3 encryption, individual security-group rules, IAM attachments and the pinned
task-definition data source. No inspected API returned an authorization error;
the explicit absence responses above are not authorization failures.
Local initialization and validation do not test provider credentials, imports
or live parity.
No plan, import, apply, destroy, state manipulation or AWS write was run.
Bedrock live inference remains blocked. The initial refreshed zero-change plan,
provider authentication and any drift resolution remain M6.7c work requiring
separate approval.
