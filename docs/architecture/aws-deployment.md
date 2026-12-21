# AWS Cloud and CI/CD architecture

This is the **implemented development smoke-test path** in `eu-north-1`, not
a continuously running production deployment. The diagram separates GitHub
validation, manually dispatched deployment, Terraform ownership and runtime
data flow. It contains no account-specific identifiers or network addresses.

```mermaid
flowchart TB
    subgraph GitHub["GitHub repository and Actions"]
        Repo["Repository"] --> CI["CI on push and pull request"]
        CI --> Python["Python: lint, format, mypy, pytest"]
        CI --> Docker["Docker: build and Mock smoke"]
        CI --> TFValidate["Terraform: backend-free fmt and validate"]
        Repo -->|manual main dispatch with CONFIRM gate| CD["CD: quality gate then deploy job"]
        CD --> OIDC["GitHub OIDC token"]
        CD --> Build["Build linux/amd64 image"]
        Build --> Publish["Publish image and verify digest"]
    end

    Terraform["Terraform: separate local-state management"]

    subgraph AWS["AWS account; workload region eu-north-1"]
        OIDCProvider["IAM GitHub OIDC provider"]
        STS["AWS STS"]
        DeployRole["Scoped IAM deployment role"]
        ECR["Private Amazon ECR repository"]
        Register["Register digest-pinned task definition"]
        Launch["Launch one standalone Fargate smoke task"]
        Cluster["ECS cluster"]
        ExecRole["ECS execution role"]
        TaskRole["ECS task role"]
        S3["Private Amazon S3 manuals"]
        Logs["CloudWatch structured logs"]
        Bedrock["Bedrock adapter implemented; live inference blocked by authorization"]

        subgraph Network["Default VPC and subnet: Terraform data sources"]
            Subnet["Default subnet"]
            SG["Restricted security group: Terraform-managed"]
            Task["Temporary ECS Fargate task"]
            Smoke["In-task Mock/S3 smoke entrypoint"]
            App["FastAPI container: Mock LLM and S3 storage"]
            Agent["ECS agent and awslogs driver"]
            Subnet --> Task
            SG --> Task
            Task --> Smoke
            Smoke -->|starts and tests loopback API| App
            Task --> Agent
        end
    end

    OIDC -->|web identity| OIDCProvider
    OIDCProvider -->|trusted token| STS
    STS -->|temporary credentials| DeployRole
    DeployRole -.->|authorizes ECR publish| Publish
    Publish -->|immutable image and verified digest| ECR
    ECR -->|verified digest| Register
    DeployRole -.->|register and pass ECS roles| Register
    Register --> Launch
    Cluster --> Launch
    DeployRole -.->|run, inspect and stop| Launch
    Launch --> Task

    ECR ==>|image pull| Agent
    ExecRole -.->|authorizes image pull and log delivery| Agent
    App ==>|read-only PDF list and get| S3
    TaskRole -.->|authorizes S3 read| App
    App ==>|JSON stdout| Agent
    Smoke ==>|sanitized smoke event| Agent
    Agent ==>|awslogs delivery| Logs
    Smoke --> Verify["CD: verify task exit and one successful smoke event"]
    Logs --> Verify
    Verify --> Cleanup["CD: StopTask and verify STOPPED"]
    Cleanup --> Task
    App -.->|optional adapter, live call blocked| Bedrock

    Terraform -.->|manages shared resources separately| ECR
    Terraform -.-> Cluster
    Terraform -.-> SG
    Terraform -.-> S3
    Terraform -.-> Logs
    Terraform -.-> ExecRole
    Terraform -.-> TaskRole
    Terraform -.-> DeployRole
    Terraform -.-> OIDCProvider
```

**How to read it:** solid arrows are deployment/control steps or containment;
thick arrows are runtime data and log flow; dashed arrows are authorization,
optional integration or separate Terraform ownership, as labeled. CI and CD
both start from the repository. **CI does not trigger CD.** The manually
dispatched CD workflow has its own quality gate and requires a main-branch
`CONFIRM` input. The diagram shows `deploy` mode; `auth-only` stops after
temporary-credential and identity checks. Terraform does **not** run during
each deployment.

## Deployment and IAM responsibilities

1. The [CI workflow](../../.github/workflows/ci.yml) runs Python quality/tests,
   a local Docker Mock smoke test and backend-free Terraform formatting and
   validation. It does not assume AWS credentials or deploy.
2. The [manual CD workflow](../../.github/workflows/cd.yml) first repeats the
   quality gate. Its deployment job requests a GitHub OIDC token and assumes
   the **scoped deployment role** through STS temporary credentials. That role
   permits ECR publication/digest verification, bounded ECS task-definition
   registration and task lifecycle operations, log reads, and passing only the
   two existing ECS roles. Positive-path role assumption was reported in the
   successful smoke; exhaustive negative-path IAM enforcement was not.
   [OIDC and permission scope](../branch-reports/m6-8c-oidc-infrastructure.md).
3. CD builds a linux/amd64 image from the [Dockerfile](../../Dockerfile),
   pushes a unique immutable tag to private ECR, verifies its digest and
   registers a task-definition revision **using that digest**. It launches
   one standalone task in the existing cluster and approved network, then
   polls the task and CloudWatch success marker. An `always()` cleanup step
   requests StopTask and verifies `STOPPED` when the task ARN is known.
   Runner loss or an ambiguous launch can defeat automatic cleanup.
   [CD behavior](../branch-reports/m6-8c-cd-workflow.md),
   [operator-reported closure](../branch-reports/m6-8d-cicd-closure.md).
4. The **ECS execution role** permits ECR image pull and CloudWatch log
   delivery. The separate **task role** grants the application read-only S3
   list/get access for the manuals prefix. The deployment role is neither
   role's runtime substitute. [IAM configuration](../../infra/terraform/iam.tf),
   [manual task validation](../branch-reports/m6-5-ecs-fargate.md).
5. The task overrides the image's normal Uvicorn command with a bounded
   [smoke entrypoint](../../src/deepinvestigator/deployment_smoke.py), which
   launches the FastAPI app on loopback. It checks S3 listing, PDF ingestion,
   source-attributed retrieval, a **separate Mock mission**, report and local
   checkpoint. Retrieval results are not consumed by that Mock mission.
   Structured application events reach CloudWatch through the `awslogs`
   driver. [Smoke results](../branch-reports/m6-8d-cicd-closure.md),
   [observability evidence](../branch-reports/m6-6-cloudwatch-observability.md).

## Terraform ownership and network boundary

The [Terraform root](../../infra/terraform/README.md) adopted existing
development resources into protected **local state**. It manages the private
ECR repository, S3 bucket/security controls, ECS cluster, restricted security
group, CloudWatch log group, ECS roles/policies, and GitHub OIDC provider and
deployment role. The default VPC and subnets are **data sources**, not
Terraform-managed resources. CD registers new task-definition revisions and
runs temporary tasks; Terraform does not own those revisions, running tasks,
images, S3 objects or network interfaces. The adoption audit reported a
point-in-time zero-change refreshed plan, not a drift guarantee.
[Terraform adoption](../branch-reports/m6-7c-terraform-adoption.md).

The task uses `awsvpc` networking inside an existing default subnet with the
restricted security group. The approved development setup used a temporary
public interface and restricted ingress; the CD smoke exercises the API on
**in-task loopback** rather than widening ingress for GitHub runners. There
is **no permanent ECS service, load balancer, NAT gateway or managed database**.
The retrieval index is process-local and in memory; JSON checkpoints reside
on local/ephemeral task storage, not a shared durable store. No production
availability, load, autoscaling, cross-task durability or comprehensive
security validation has been performed. [Fargate scope](../branch-reports/m6-5-ecs-fargate.md),
[CI/CD limits](../branch-reports/m6-8d-cicd-closure.md).

The Bedrock Converse adapter is implemented and offline-tested, but **live
Bedrock inference remains blocked by authorization**. All validated AWS smoke
missions used Mock inference. [Provider boundary](../branch-reports/m6-s3-storage.md),
[CI/CD closure](../branch-reports/m6-8d-cicd-closure.md).
