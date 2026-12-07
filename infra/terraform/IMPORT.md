# Import guide — M6.7c completed

M6.7c imported all 16 resources below into the restricted local state. Do not
repeat these imports. Future adoption or state operations require separate
authorization. The mandatory state and private variable paths are documented
in the [Terraform README](./README.md); omitting the state path risks using an
empty default state.

Before any state operation, separately obtain approval; re-inventory settings,
confirm account and region, test temporary provider authentication, secure and
back up local state, and verify import syntax against AWS provider 6.66.0
documentation. A Terraform import modifies local state even when it does not
change AWS. Bind each remote object to exactly one state address. Use private
values from the inventory, never the examples below as actual IDs.

| Terraform address | Import identifier |
| --- | --- |
| `aws_s3_bucket.documents` | bucket name |
| `aws_s3_bucket_public_access_block.documents` | bucket name |
| `aws_s3_bucket_ownership_controls.documents` | bucket name |
| `aws_s3_bucket_server_side_encryption_configuration.documents` | bucket name |
| `aws_ecr_repository.application` | repository name |
| `aws_iam_policy.task`, `aws_iam_policy.execution` | each policy ARN |
| `aws_iam_role.task`, `aws_iam_role.execution` | each role name |
| `aws_iam_role_policy_attachment.task`, `aws_iam_role_policy_attachment.execution` | each `role-name/policy-ARN` |
| `aws_security_group.ecs` | security group ID |
| `aws_vpc_security_group_ingress_rule.api`, `aws_vpc_security_group_egress_rule.https` | respective security group rule IDs |
| `aws_cloudwatch_log_group.application` | log group name |
| `aws_ecs_cluster.application` | cluster name |

After separate approval, import incrementally and inspect each binding. Review a
refreshed plan only after all imports; the target is zero creates, updates,
replacements, deletions or policy/rule/task-definition changes. An import or
plan is not approval for apply. Investigate any drift, provider normalization,
cluster capacity-provider associations, S3 encryption settings and tags rather
than hiding differences or automatically applying them. Data sources are not
imported. Revision 2 remains externally managed; revisit ownership before CI/CD.
