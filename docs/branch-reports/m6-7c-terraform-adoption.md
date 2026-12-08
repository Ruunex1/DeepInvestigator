# M6.7c Terraform resource adoption

The user independently confirmed the intended AWS account and reported that
BitLocker protection was on with 100% of used space encrypted. The AWS CLI
temporary login session was used through native AWS provider credential
discovery; a read-only Terraform preflight successfully read all three data
sources. The pre-import refresh-only preflight returned exit code 2 for
output-only changes; it was not applied.

All 16 declared resource instances were imported individually into local
state. The three data sources were read, not imported. There were no import
failures. PDF objects, images, task instances, task definition revision 2,
network interfaces, shared networking and cluster capacity-provider
associations remain outside managed resource scope.

The initial refreshed plan proposed three in-place changes solely to mark
two IAM trust policies and an ingress CIDR as sensitive; Terraform explicitly
reported their values as unchanged. The local HCL now uses `nonsensitive`
at those resource expressions while retaining sensitive input variables. This
aligns sensitivity metadata, not AWS configuration; plan output can reveal
these values and must stay private. No `ignore_changes` was added.

After correction, the refreshed plan reported **no changes**, detailed exit
code **0**. No output-only changes were present in that final plan. This
point-in-time comparison is not a guarantee against future drift.
Recursive formatting check, Terraform validation and explicit-path state
listing passed; the listing contained 16 resource instances and three data
sources. Git ignore checks covered state, backups, variables and a sample
saved-plan path. A targeted scan found no known account ID, bucket name,
developer CIDR or common AWS access-key/private-key patterns in the deliverable
files; this is not a comprehensive secret audit.

The state, automatic and post-import backups, private variables, import logs
and plan output reside in the Git-ignored `infra/terraform/inventory/`
directory, with inheritance disabled and access restricted to the executing
user and SYSTEM. The user confirmed full-disk encryption. There was no
pre-existing state to back up; a post-import state backup was created in that
directory. State-aware commands must use the explicit path in the
[Terraform README](../../infra/terraform/README.md); otherwise the default
empty state could be selected. These local files can contain identifiers and
must never be committed.

No apply, destroy, remote AWS modification, IAM change or infrastructure
creation was performed. Bedrock live inference remains blocked. Terraform
warns that the CLI `-state` flag is deprecated; moving the state path into a
backend configuration is a future separately reviewed change. Local state is
not a collaborative or disaster-recovery backend.
