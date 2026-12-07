# Terraform: existing development infrastructure

This root describes the manually provisioned environment; it has **not** been
imported or checked against a live Terraform plan. It uses local state and
temporary credentials from the AWS provider's standard chain. Never put
credentials in configuration or variable files. Before using the provider,
verify the active account independently and set the intended account ID:
`allowed_account_ids` is an additional guard, not a substitute for review.

Copy `terraform.tfvars.example` to ignored `terraform.tfvars` and replace all
examples with verified current values, including the *existing* ingress CIDR.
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
provider authentication or prove parity with AWS. Do not run a live plan,
import, apply, destroy or state modification without the separately required
approval. See [IMPORT.md](./IMPORT.md) for the adoption procedure.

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
as `*.tfplan` (ignored), protect it like state and do not apply without approval.

Provider reference: [AWS provider 6.66.0 documentation](https://registry.terraform.io/providers/hashicorp/aws/6.66.0/docs).
