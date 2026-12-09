# Terraform: existing development infrastructure

This root describes the manually provisioned environment imported into local
state during M6.7c. The refreshed plan then reported no changes; this is a
point-in-time result. It uses local state and
temporary credentials from the AWS provider's standard chain. Never put
credentials in configuration or variable files. Before using the provider,
verify the active account independently and set the intended account ID:
`allowed_account_ids` is an additional guard, not a substitute for review.

Use `terraform.tfvars.example` as a guide to create the ignored JSON file
`inventory/private.tfvars.json`, with verified current values, including the
*existing* ingress CIDR.
The example addresses are placeholders, not approved infrastructure settings.
Do not print or commit private variables, account IDs, CIDRs, plans or state.
Local state and plans can contain sensitive data; store them on encrypted
storage with restricted Windows permissions and an encrypted backup.

```powershell
terraform init
terraform fmt -check -recursive
terraform validate
```

Initialization downloads the pinned provider; validation does not establish
provider authentication or prove parity with AWS. The M6.7c provider
authentication and refreshed plan did succeed with the temporary login.
See [IMPORT.md](./IMPORT.md) for state and approval requirements.

## Mandatory local state path

The adopted state is **not** the default `terraform.tfstate` in this root.
It is `inventory/terraform.tfstate`; private variables are in
`inventory/private.tfvars.json`. Both are ignored. The inventory directory
is ACL-restricted and resides on the user-confirmed BitLocker-protected drive.
Losing this directory or running a state-aware command without the explicit
path can make Terraform see an empty state and propose creating existing
resources. The following commands assume the working directory is this
Terraform root:

```powershell
terraform state list '-state=inventory/terraform.tfstate'
terraform plan '-state=inventory/terraform.tfstate' '-var-file=inventory/private.tfvars.json' '-input=false' '-detailed-exitcode'
```

For any separately approved import, also supply
`-state=inventory/terraform.tfstate`, `-backup=inventory/terraform.tfstate.backup`,
and `-var-file=inventory/private.tfvars.json`. Preserve the directory ACL and
encrypted backups. The CLI currently warns that `-state` is deprecated; a
future backend-path migration needs its own review. Never silently fall back
to the default state. Do not apply, destroy or modify remote resources without
separate approval.

S3 objects, images, tasks and ENIs remain outside Terraform. The default VPC,
default subnets and exact task definition revision are data sources, not managed
resources. Cluster capacity-provider associations are not owned by this root.
The unversioned bucket's absent versioning configuration, bucket policy and
lifecycle configuration are not managed. Their absence must be rechecked.

`prevent_destroy` protects the bucket, its managed security controls, ECR
repository and log group while their blocks remain in configuration. Removing a
block also removes its protection; it cannot protect against console/API
changes or all provider-level side effects. S3 force destruction and ECR force
deletion are disabled. Review every proposed action; never use destroy as an
exercise against imported infrastructure. Save any subsequently approved plan
under `inventory/` as `*.tfplan`, protect it like state and do not apply
without approval.

The account ID and developer CIDR variables remain sensitive, but their values
are explicitly declassified in the IAM trust-policy and ingress-rule resource
expressions to avoid sensitivity-only changes after import. Terraform plan
output and state can consequently contain those values: keep both in the
restricted, ignored directory and never paste unredacted output into reports.

Provider reference: [AWS provider 6.66.0 documentation](https://registry.terraform.io/providers/hashicorp/aws/6.66.0/docs).

## GitHub OIDC deployment role

The GitHub OIDC provider and deployment role, policy and attachment were
provisioned on December 8, 2026, according to the human operator. Local state
inspection confirmed the four resource addresses. A later operator-reported
smoke run validated live role assumption and ECS authorization on the positive
path; exhaustive negative-path IAM enforcement remains untested. The branch-specific
trust policy and significant residual permissions, the verified GitHub
subject configuration, and the sanitized plan are documented in the
[OIDC infrastructure report](../../docs/branch-reports/m6-8c-oidc-infrastructure.md).
Review the live account, exact token subject, security trade-offs and plan
before requesting separate approval for any future AWS change. The
[manual CD workflow](../../docs/branch-reports/m6-8c-cd-workflow.md) has been
validated in a temporary AWS smoke test and does not change this Terraform
ownership boundary. See the [CI/CD closure report](../../docs/branch-reports/m6-8d-cicd-closure.md).
