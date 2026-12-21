# DeepInvestigator AI

**Evidence-Grounded Multimodal Investigation Agent for Industrial Systems**

DeepInvestigator AI is an industrial investigation prototype that combines advanced RAG, tool-augmented LLM orchestration, structured operational analytics, and specialized visual anomaly detection. It traces candidate findings to source evidence and verifies them before reporting. The project emphasizes reproducible evaluation, explicit failure handling, and cost-conscious local and AWS delivery.

**Technology:** Python 3.12 · FastAPI · Pydantic · Mock/Ollama/Bedrock adapters · dense retrieval/BM25/RRF · SQLite · PyTorch · Docker · Terraform · GitHub Actions

## Overview and industrial problem

Investigating a production-line incident can require reconciling a technical manual, sensor records, and images while separating observations from inferences. This repository implements those evidence paths in a local-first modular monolith, with typed tools and bounded mission execution. It is an engineering prototype, not a validated autonomous investigator or production service.

### Selected results

| Evidence level | Result | Scope |
| --- | --- | --- |
| Component · PatchCore | **98.41%** macro image AUROC | Three MVTec AD categories ([report](docs/branch-reports/m5-r6a-industrial-anomaly-detection.md)) |
| Component · PDF retrieval | **8/8** expected pages at top 5 | Evaluated MiniLM, BM25, and RRF configurations; abstention 0/1 ([comparison](docs/branch-reports/m5-r4c-cross-encoder-reranking.md)) |
| Component · structured analytics | **25/25** cases | Fictional operational data ([report](docs/branch-reports/m5-r6d-structured-analytics.md)) |
| Scripted integration | **20/20** expected outcomes | Scripted decisions, mostly simulated visual outputs ([report](evals/reports/multimodal_dev_v1.md)) |

The [detailed evaluation](#evaluation-highlights) separates these results from the partial real-generative campaign; none is a system-wide accuracy score.

## Key capabilities and validation status

- **Document evidence:** Text-PDF ingestion with source/page IDs, dense embeddings, BM25, RRF, and optional cross-encoder reranking; evaluated on a small PDF corpus.
- **Controlled missions:** Provider-neutral Mock, Ollama, and Bedrock Converse adapters; typed allow-listed tools, configurable budgets, local checkpoints, and optional iterative rounds. Scripted integration is validated; real-generative functional success is not.
- **Verified findings:** Evidence provenance, structural citations, conservative document semantics, and deterministic analytics/visual claim checks. Neural semantic verification remains experimental.
- **Industrial data paths:** Read-only SQLite analytics for fictional factory records and opt-in CPU PatchCore visual analysis, each component-benchmarked separately.
- **Delivery:** FastAPI, local Docker, structured JSON events, Terraform-managed development resources, and a manual GitHub Actions OIDC deployment path. Temporary AWS smoke tests used Mock inference; live Bedrock authorization is blocked.

The default fresh-clone configuration uses the deterministic Mock provider, local storage, hashing retrieval, conservative Rules verification, and a single tool-selection round. MiniLM, hybrid retrieval, reranking, iterative execution, analytics, and PatchCore are explicit opt-ins. The experimental local VLM is not trusted visual evidence. See [configuration and setup details](docs/development-guide.md).

## System architecture overview

FastAPI composes one mission service with provider-neutral LLM contracts, a controlled tool registry, retrieval, evidence collectors, citation/claim verification, and local JSON checkpoints. Solid arrows show default or shared paths; dashed arrows show optional or experimental paths.

```mermaid
flowchart TB
    User["API consumer"] --> API["FastAPI"]
    subgraph App["Python modular monolith"]
        API --> Mission["MissionService: bounded workflow"]
        Mission --> Port["Provider-neutral LLM port"]
        Port --> Mock["Mock: default"]
        Port -.-> Ollama["Ollama: optional local"]
        Port -.-> Bedrock["Bedrock: adapter; live inference blocked"]

        Mission --> Tools["Typed native tool registry"]
        Tools --> Echo["echo_objective: Mock demo"]
        Tools --> Search["Document search"]
        Search --> Index["In-memory retrieval index"]
        API --> Storage["Document storage: local default / S3 optional"]
        Storage --> Index
        Index --> Dense["Dense: hashing default / MiniLM optional"]
        Index -.-> BM25["BM25: optional sparse"]
        Dense -.-> RRF["RRF: optional hybrid fusion"]
        BM25 -.-> RRF
        Dense --> Evidence
        BM25 -.-> Evidence
        RRF -.-> Evidence
        Tools -.-> Analytics["Read-only analytics: opt-in"]
        Tools -.-> Vision["PatchCore: opt-in experimental"]

        Evidence["Native evidence + provenance"]
        Analytics --> Evidence
        Vision --> Evidence
        Mission --> Candidates["Candidate findings"]
        Candidates --> Citation
        Evidence --> Citation["Structural citation checks"]
        Citation --> Verify["Document semantic / typed modality checks"]
        Verify --> Report["Deterministic report + limitations"]
        Mission --> Checkpoint["Local JSON checkpoints"]
        Mission --> Logs["Structured JSON events"]
        API --> Logs
    end
```

The Mock demo calls `echo_objective`; it does not search documents or produce cited findings. Optional adapters add Ollama or Bedrock, S3-backed PDF input, read-only factory analytics, and approved PatchCore assets. Retrieval indexes are process-local; checkpoints are local files. The [mission execution and verification diagram](docs/architecture/iterative-mission-workflow.md#as-built-mission-execution-and-verification) shows how findings are accepted or withheld. See also the [modular-monolith ADR](docs/adr/0001-modular-monolith-local-first.md) and [multimodal composition](docs/architecture/multimodal-mission-composition.md).

## Local Mock quickstart

Prerequisites: [uv](https://docs.astral.sh/uv/) and Python 3.12 (the project requires `>=3.12,<3.13`). From the repository root, use a clean shell without inherited `DEEPINVESTIGATOR_*` overrides; the [demonstration guide](docs/demo.md) shows explicit Mock/local settings and disabled AWS metadata access. Then run:

```sh
uv sync --locked
uv run --no-sync python scripts/demo_m1.py
```

The script submits a synthetic incident objective through the FastAPI application using its test client, then prints a structured report. It requires **no AWS credentials, neural-model download, private dataset, MVTec assets, local PDF corpus, or running server**. It validates the API and Mock mission lifecycle—not evidence-grounded industrial reasoning. In an isolated tracked-source export on Windows, locked dependency installation took **21.505 s** and the Mock demo took **6.432 s**; these are separate, single-machine observations, not time guarantees or a literal fresh-clone test. See the [demonstration guide](docs/demo.md) for the observed output and environment controls.

For an interactive API, run `uv run --no-sync uvicorn deepinvestigator.api.app:app --reload --host 127.0.0.1`, then open `http://127.0.0.1:8000/docs` or `/health`. On Windows PowerShell, use the same commands; if a newly installed `uv` is not recognized, open a new terminal. The [development guide](docs/development-guide.md) retains detailed setup. Demo B in the [demonstration guide](docs/demo.md) walks through published scripted evidence, not real-LLM inference. Real-generative limitations are reported [below](#evaluation-highlights).

## Evaluation highlights

Results below come from different protocols and **must not be pooled into one system accuracy figure**. Reports state denominators, configurations, and limitations.

| Evidence category | Observed result | Interpretation |
| --- | --- | --- |
| Component: visual anomaly detection | PatchCore-style detector: **98.41% macro image AUROC** across Bottle, Cable, and Metal Nut on MVTec AD | Experimental three-category result; Cable contributed 25 of 28 missed anomalies at the frozen threshold. Pixel metrics have a narrower independent-audit basis. [Report](docs/branch-reports/m5-r6a-industrial-anomaly-detection.md) |
| Component: PDF retrieval | MiniLM dense, BM25, and MiniLM+BM25 RRF each retrieved **8/8 expected pages at top 5** | Eight expected pages in a small manual corpus; safe abstention was **0/1**. Optional reranking gave no coverage gain and worsened ranking/latency on this split. [Comparison](docs/branch-reports/m5-r4c-cross-encoder-reranking.md) |
| Component: structured analytics | **25/25 cases**, including **14/14 numerical** checks | Fictional CSV records and independent reference arithmetic; not evidence of agent reasoning. [Report](docs/branch-reports/m5-r6d-structured-analytics.md) |
| Scripted multimodal integration | **20/20 expected outcomes**, **24/24 evidence provenance/propagation**, **0/10 unsafe acceptances** | Scripted decisions, real fixture analytics/PDF retrieval, and mostly simulated visual outputs validate software wiring—not real LLM reasoning or detection quality. [Report](evals/reports/multimodal_dev_v1.md) |
| Real-generative reserved-final campaign | **3/6 missions attempted; 2/3 technically completed; 0/3 functionally completed; one persisted provider timeout; zero accepted findings** | Closed partial campaign. Visual, combined, and abstention cases were not executed. Zero accepted findings is **not** a safety-success rate. [Report](evals/reports/real_multimodal_r7_final_partial.md) |

The [portfolio evaluation summary](docs/evaluation-summary.md) compares these evidence tiers and links their source reports. The [evaluation datasets](evals/datasets/) and [reports](evals/reports/) preserve published protocols and results. The reserved-final split is author-created and not independently human-reviewed; the [earlier real-LLM study](docs/branch-reports/m5-r5b-real-llm-evaluation.md) is development evidence, not an extension of the final campaign.

## Cloud deployment and DevOps

```mermaid
flowchart TB
    Repo["GitHub repository"] --> CI["CI: Python, Docker, Terraform validation"]
    Repo -->|manual dispatch on main| CD["CD: quality gate and OIDC/STS role"]
    CD --> Image["Build, publish and verify ECR digest"]
    Image --> Task["Temporary ECS Fargate Mock/S3 smoke task"]
    Task --> S3["Private S3 PDFs"]
    Task --> Logs["CloudWatch JSON logs"]
    Task --> Stop["CD: stop task and verify cleanup"]
    Terraform["Terraform: separate local-state management"] -.-> Shared["Shared ECR, S3, cluster, IAM, network and logs"]
```

CI does **not** trigger CD; Terraform manages shared development resources separately rather than running on every deployment. The [detailed AWS architecture](docs/architecture/aws-deployment.md) distinguishes deployment, IAM and runtime data paths.

The optional AWS development path uses read-only S3 PDF input, ECR images, temporary ECS Fargate tasks, CloudWatch logs, and Terraform-adopted infrastructure. Python, Docker, and backend-free Terraform checks run in CI. A manually dispatched GitHub Actions workflow uses OIDC temporary credentials to publish an image by digest, run one bounded Mock/S3 smoke task, inspect logs, and request cleanup. The successful run and its limitations are documented in the [CI/CD closure](docs/branch-reports/m6-8d-cicd-closure.md); infrastructure scope is in the [Terraform guide](infra/terraform/README.md).

Cloud smoke tests used **Mock inference**. Live Bedrock inference remains blocked by authorization. Temporary task success does not establish production availability, scalability, cross-task checkpoint durability, or comprehensive security validation. No AWS resources are required for local use.

## Technology stack

Python 3.12 and uv; FastAPI and Pydantic; provider-neutral LLM contracts with Mock, Ollama, and Bedrock adapters; local PDF ingestion and in-memory dense/BM25 retrieval; optional Sentence Transformers-style MiniLM and cross-encoder models; read-only SQLite analytics; PyTorch-based CPU PatchCore experiment; Docker; Terraform; GitHub Actions and AWS OIDC; Ruff, mypy, and pytest. The workflow is implemented in the application service, **not LangGraph**. See [pyproject.toml](pyproject.toml) for exact dependency groups and [ADR 0001](docs/adr/0001-modular-monolith-local-first.md) for the modularity decision.

## Repository structure

| Path | Purpose |
| --- | --- |
| [`src/deepinvestigator/`](src/deepinvestigator/) | API, domain contracts, providers, retrieval, mission service, tools, vision, storage, and observability |
| [`tests/`](tests/) | Offline-first unit and integration checks |
| [`evals/`](evals/) | Versioned evaluation datasets, runners, and published reports |
| [`docs/`](docs/) | Architecture decisions, design notes, development guide, and scoped closure reports |
| [`scripts/`](scripts/) | Local demos, preparation utilities, and explicitly invoked evaluations |
| [`infra/terraform/`](infra/terraform/) and [`.github/workflows/`](.github/workflows/) | Development infrastructure and CI/manual deployment workflows |

## Known limitations

- The partial real-generative final campaign delivered **zero functional completions**; CPU inference had significant latency/memory pressure and one persisted timeout.
- Conservative semantic verification can reject supported claims; an observed development false-rejection candidate remains unresolved. The neural semantic backend is experimental, with limited supported-claim recall and residual unsafe acceptance on a provisional set ([semantic report](docs/branch-reports/m5-r3b6-semantic-heldout.md)).
- The optional VLM experiment was unsuccessful as trusted visual evidence: 23/30 schema-valid responses but 0/12 decided anomaly recall, with strong prompt-example reproduction ([VLM report](docs/branch-reports/m5-r6b-vlm-closure.md)). Video understanding is deferred.
- Evaluation splits and references were author-created, with limited independent human review. MVTec images and fictional factory records are **not linked operational data**; neither supports a cross-dataset causal conclusion.
- Bedrock live access is blocked. AWS validation covered temporary Mock/S3 smoke paths, not a production service. Local in-memory indexes and file checkpoints are not a distributed durability design.

## Curated documentation

- **Start and configure:** [portfolio demonstration](docs/demo.md), [development and experimental setup](docs/development-guide.md), [task tracker](TASKS.md), [data card and licensing](docs/data_card.md).
- **Architecture and evidence:** [modular-monolith ADR](docs/adr/0001-modular-monolith-local-first.md), [iterative workflow](docs/architecture/iterative-mission-workflow.md), [multimodal composition](docs/architecture/multimodal-mission-composition.md), [modality-specific verification](docs/architecture/modality-verification.md).
- **Results:** [portfolio evaluation summary](docs/evaluation-summary.md), [PatchCore](docs/branch-reports/m5-r6a-industrial-anomaly-detection.md), [retrieval comparison](docs/branch-reports/m5-r4c-cross-encoder-reranking.md), [analytics](docs/branch-reports/m5-r6d-structured-analytics.md), [scripted integration](evals/reports/multimodal_dev_v1.md), [partial real-generative final](evals/reports/real_multimodal_r7_final_partial.md).
- **Delivery:** [AWS Cloud and CI/CD architecture](docs/architecture/aws-deployment.md), [Docker validation](docs/branch-reports/m6-4a-docker.md), [Terraform adoption](docs/branch-reports/m6-7c-terraform-adoption.md), [CI/CD smoke closure](docs/branch-reports/m6-8d-cicd-closure.md).
- **Career and interviews:** [project pitches, resume material and technical Q&A](docs/interview-guide.md).
