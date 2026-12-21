# DeepInvestigator AI — career and interview guide

DeepInvestigator AI is a **personal AI Engineering portfolio project** by an
experienced Computer Vision / ML Engineer expanding into LLM systems, RAG,
backend engineering and AWS delivery. Use the wording below with the
[architecture](../README.md#system-architecture-overview),
[local demo](demo.md) and [four-tier evaluation summary](evaluation-summary.md).
Component benchmarks, scripted integration, real-generative attempts and cloud
smoke tests are separate evidence—not one autonomous-agent success metric.

## Project pitches

### 30-second recruiter pitch

“I built DeepInvestigator AI as a personal portfolio project for industrial
incident investigation. It combines source-attributed PDF retrieval, bounded
LLM tool use, read-only operational analytics and specialized visual anomaly
detection, then checks evidence before reporting findings. I evaluated the
components, exercised the workflow with scripted decisions, and deployed a
temporary Mock/S3 smoke path on AWS. The real-generative results also expose
where the system is not yet reliable, which makes the project an honest example
of AI Engineering rather than a production claim.”

### 90-second technical interview pitch

“The problem is that an industrial investigation may need manual rules,
operational records and visual observations, while a fluent LLM answer can
still have the wrong source or unsupported causal language. I implemented a
FastAPI modular monolith with a provider-neutral Mock/Ollama/Bedrock port,
typed tools, bounded mission state and local checkpoints. The retrieval layer
supports dense embeddings, BM25 and RRF; the optional analytics tool uses
read-only SQLite, while PatchCore produces typed anomaly observations. A
candidate finding must resolve its evidence IDs and then pass document
semantic verification or exact typed-observation checks. The report summary
is deterministic, not another unconstrained LLM output.

“The component results are promising but narrow: the evaluated MiniLM/BM25/RRF
retrievers found **8/8 expected pages at top 5** on a small PDF set,
[structured analytics passed 25/25 cases](branch-reports/m5-r6d-structured-analytics.md),
and the three-category PatchCore experiment reached **98.41% macro image
AUROC**. [Retrieval source](branch-reports/m5-r4c-cross-encoder-reranking.md),
[detector source](branch-reports/m5-r6a-industrial-anomaly-detection.md). A
scripted workflow suite met **20/20 expected outcomes**, but the closed
real-generative final campaign functionally completed **0/3 attempted
missions**. [Scripted source](../evals/reports/multimodal_dev_v1.md),
[R7 source](../evals/reports/real_multimodal_r7_final_partial.md). My main
lesson is that component quality and integration correctness do not guarantee
useful end-to-end agent behavior.”

### Five-minute architecture walkthrough

1. **Problem and boundaries (0:00–0:40).** Explain the industrial manual +
   records + image scenario. Retrieved text is untrusted data; MVTec images
   are not linked to fictional factory records. The project is a prototype,
   not a diagnosis or root-cause engine. [Scope](../README.md#overview-and-industrial-problem).
2. **API and orchestration (0:40–1:30).** FastAPI composes one
   `MissionService`. The default Mock path performs one tool-selection round;
   opt-in iteration can use bounded dependent rounds. Typed tool schemas,
   step/tool/token/time limits and checkpointed state constrain execution.
   Ambiguous in-flight work fails closed rather than claiming exactly-once
   recovery. [Workflow](architecture/iterative-mission-workflow.md).
3. **Evidence acquisition (1:30–2:25).** PDF ingestion records document,
   page and chunk identities. Search can use hashing dense by default, or
   pinned MiniLM, BM25 and RRF experimentally; optional reranking stays off
   after a measured ranking/latency regression. Analytics accepts typed
   read-only operations, not arbitrary SQL. PatchCore is opt-in and returns
   calibrated anomaly-distance observations, not defect diagnoses.
   [Retrieval](branch-reports/m5-r4c-cross-encoder-reranking.md),
   [analytics](branch-reports/m5-r6d-structured-analytics.md),
   [vision](branch-reports/m5-r6a-industrial-anomaly-detection.md).
4. **Verification and reporting (2:25–3:20).** Native collectors attach
   evidence IDs and provenance. Structural checks require resolving citations;
   document claims pass a conservative semantic verifier, while analytics and
   visual claims must match their typed evidence snapshots. Supported typed
   observations replace model-supplied prose; rejected claims contribute
   limitations, and reports are deterministic. [Verification](architecture/modality-verification.md).
5. **Evaluation (3:20–4:20).** Separate component benchmarks from the
   **20/20 scripted integration outcomes** and the **0/3 functional R7
   result**; the latter also had a provider timeout and three unexecuted
   cases. Neither zero accepted findings nor resolved citation IDs prove
   factual safety. [Scripted report](../evals/reports/multimodal_dev_v1.md),
   [partial R7 report](../evals/reports/real_multimodal_r7_final_partial.md).
6. **Delivery and next boundary (4:20–5:00).** Local development uses Mock
   and file checkpoints. Docker, Terraform adoption, GitHub Actions OIDC and
   a temporary S3/Fargate/CloudWatch smoke path demonstrate delivery skills,
   but cloud inference was Mock and Bedrock live access remains blocked.
   Durable distributed execution, authentication/TLS and load validation are
   future work. [Cloud closure](branch-reports/m6-8d-cicd-closure.md).

## Resume material

**Project title:** DeepInvestigator AI — Evidence-Grounded Industrial Investigation Prototype *(personal portfolio project)*

**One-line description:** Built a local-first FastAPI investigation prototype
combining RAG, bounded LLM tools, typed analytics/vision evidence and
fail-closed verification, with reproducible component and cloud smoke evidence.

**Three-bullet AI Engineer version:**

- Designed a provider-neutral Mock/Ollama/Bedrock integration and bounded,
  checkpointed FastAPI mission workflow with typed tool contracts, source
  provenance, citation checks and deterministic reports; Bedrock was validated
  offline, not through successful live inference.
- Benchmarked separate components: **8/8** expected PDF pages retrieved at
  top 5 with evaluated MiniLM/BM25/RRF modes, **25/25** fictional analytics
  cases, and **98.41%** macro image AUROC for a three-category MVTec PatchCore
  experiment. [Retrieval](branch-reports/m5-r4c-cross-encoder-reranking.md),
  [analytics](branch-reports/m5-r6d-structured-analytics.md),
  [vision](branch-reports/m5-r6a-industrial-anomaly-detection.md).
- Built a locked local/Docker workflow and GitHub Actions CI plus manual OIDC
  deployment to a temporary Mock/S3 Fargate task, with Terraform adoption and
  structured CloudWatch logging; documented the absence of production or
  live-Bedrock validation. [Delivery report](branch-reports/m6-8d-cicd-closure.md).

**Two-bullet space-constrained version:**

- Built a personal FastAPI/RAG investigation prototype with provider-neutral
  LLM adapters, bounded typed tools, evidence provenance, citation/claim
  verification and local checkpoints.
- Evaluated retrieval, analytics and PatchCore components separately and
  validated scripted workflow integration plus a temporary GitHub OIDC/AWS
  Mock/S3 smoke path; disclosed incomplete real-generative functional results.
  [Evidence summary](evaluation-summary.md).

**Technical keywords:** Python 3.12, FastAPI, Pydantic, LLM provider adapters,
Ollama, Bedrock Converse (offline-tested), RAG, dense embeddings, BM25, RRF,
cross-encoder reranking (optional), typed tool orchestration, evidence
provenance, semantic verification, SQLite analytics, PatchCore, PyTorch,
pytest, Ruff, mypy, Docker, Terraform, S3, ECS Fargate, CloudWatch, GitHub
Actions, OIDC. Do **not** list LangGraph, MCP or video understanding as
implemented runtime integrations.

## LinkedIn and GitHub copy

**LinkedIn Projects description:** DeepInvestigator AI is my personal
AI Engineering portfolio project for evidence-grounded industrial
investigations. I built a modular FastAPI workflow with advanced RAG,
bounded native tools, read-only analytics, specialized PatchCore observations
and claim verification, then published separate component, scripted,
real-generative and AWS smoke results. The partial generative campaign did
not establish functional investigation success. [Results](evaluation-summary.md).

**Project launch post draft (publish only when the repository is ready):**

> I have been building DeepInvestigator AI, a personal project at the
> intersection of my CV/ML background and broader AI Engineering. The goal
> is to investigate industrial questions using technical PDFs, structured
> records and visual observations while keeping evidence IDs and limitations
> attached to every report.
>
> The system uses FastAPI, dense/BM25/RRF retrieval, bounded typed tools,
> deterministic analytics and an experimental PatchCore detector. It also
> has local Mock reproducibility and a temporary GitHub OIDC/AWS Mock/S3
> delivery path. I published separate component and scripted results—and a
> candid partial real-LLM evaluation that did not achieve functional success.
>
> The most useful lesson: strong component metrics and clean integration
> tests are not substitutes for end-to-end generative evaluation. The
> repository documents the architecture, demo, measured trade-offs and
> remaining work. [Add repository link when ready.]

**Suggested GitHub description:** Evidence-grounded industrial investigation
prototype with RAG, bounded typed tools, analytics/PatchCore observations,
verification and reproducible evaluation.

## Technical interview questions

1. **Why an investigation agent rather than a RAG chatbot?** The objective
   can require document passages, operational calculations and visual
   observations across dependent steps. Typed tools and mission state let me
   bound those steps and preserve evidence; the real-generative evaluation
   shows this capability is not yet reliable end to end.
2. **Why a modular monolith?** One process keeps local reproduction and
   testing cheap while domain contracts separate API, providers, retrieval,
   tools and verification. I would split workers only after measured load or
   isolation needs justify it. [ADR](adr/0001-modular-monolith-local-first.md).
3. **Why custom orchestration instead of LangGraph?** The implemented flow
   needed explicit budgets, typed tool dispatch, citation gates and checkpoint
   behavior in one service. A framework would be justified if measured
   complexity outgrew that flow; LangGraph is not an implemented dependency.
   [Workflow](architecture/iterative-mission-workflow.md).
4. **What does the provider-neutral abstraction buy you?** Typed messages,
   tool calls, results and usage metadata keep mission logic independent of
   Mock, Ollama and Bedrock Converse. It enables offline tests, but does not
   make model capabilities or live Bedrock authorization interchangeable.
5. **Dense retrieval or BM25?** Dense MiniLM can capture semantic similarity;
   BM25 rewards exact technical terms. On the small PDF split both reached
   **8/8** expected pages at top 5, while BM25 was much faster; this is not
   proof of general dominance. [Comparison](branch-reports/m5-r4c-cross-encoder-reranking.md).
6. **What does reciprocal rank fusion do?** RRF combines ranks from the
   dense and BM25 lists without requiring their scores to share a scale.
   It had the best measured first-relevant-page ranking (**MRR@5 0.905**)
   on this split. [Comparison](branch-reports/m5-r4c-cross-encoder-reranking.md).
7. **Why leave reranking optional?** The cross-encoder preserved recall but
   lowered MRR@5 from **0.905 to 0.762** and raised warm mean latency from
   **32.49 to 934.83 ms** versus hybrid RRF in one local comparison. This
   argues against making it the default, not against all rerankers.
   [Report](branch-reports/m5-r4c-cross-encoder-reranking.md).
8. **How do provenance and citation checks differ?** Native collectors store
   source identity, page/record/asset metadata and stable evidence IDs.
   Structural checks verify that cited IDs resolve; semantic or typed checks
   then ask whether the *claim* is supported. A valid ID alone is insufficient.
   [Verification](architecture/modality-verification.md).
9. **Why can semantic verification falsely reject?** Default Rules are narrow:
   on the provisional 30-case set they accepted **0/9** supported claims,
   while guarded MiniLM V2 accepted **2/9** but had **1/21** unsafe
   acceptances. A supported development claim also received an
   `insufficient_evidence` verdict. I keep neural verification opt-in and
   do not infer safety from abstention. [Semantic report](branch-reports/m5-r3b6-semantic-heldout.md),
   [development review](branch-reports/m5-r7-1-final-evaluation-preparation.md).
10. **Does this solve prompt injection?** No. The workflow instructs the
    provider to treat retrieved text as data and exposes only registered,
    bounded tools; deterministic citation checks reduce some downstream
    harm. The real model's instruction-following and adversarial robustness
    still need independent testing. [Mission policy](../src/deepinvestigator/services/missions.py),
    [workflow bounds](architecture/iterative-mission-workflow.md).
11. **How is analytics constrained?** The optional adapter accepts typed,
    allow-listed record/statistical operations rather than SQL from the
    model. It uses query-only SQLite and a deny-by-default authorizer; values
    carry dataset identity and record provenance. [Analytics report](branch-reports/m5-r6d-structured-analytics.md).
12. **What makes analytics and visual evidence “typed”?** A candidate
    includes a modality-specific observation snapshot and one citation.
    Verification compares the snapshot with native evidence and replaces
    model prose with a deterministic observed-fact statement. It does not
    prove a causal link or detector accuracy. [Contract](architecture/modality-verification.md).
13. **How does PatchCore work here?** A frozen ResNet-18 extracts patch
    descriptors; a bounded normal-only memory bank supplies nearest-neighbor
    distances, and the maximum patch distance is the image score. Frozen
    category thresholds yield **0.984120 macro image AUROC** but Cable recall
    only **0.728261**. Scores are not probabilities. [Detector report](branch-reports/m5-r6a-industrial-anomaly-detection.md).
14. **Why not trust the small VLM?** On 30 MVTec images it attempted every
    request but produced only **23/30** schema-valid outputs and **0/12**
    decided anomaly recall; valid descriptions repeated the prompt example.
    JSON validity did not establish visual understanding, so it remains an
    opt-in experiment outside trusted mission evidence. [VLM report](branch-reports/m5-r6b-vlm-closure.md).
15. **How are tool calls bounded?** Mission budgets cover steps, tool
    attempts, reported tokens, elapsed time and retries; optional iterative
    rounds share those limits. Checks are cooperative, so an in-flight call
    may exceed a nominal wall-clock or token ceiling. [Workflow](architecture/iterative-mission-workflow.md).
16. **What can checkpoint recovery guarantee?** A completed iterative tool
    result and cursor are persisted together so resume can avoid replaying
    that stored result. An in-flight provider or tool operation is ambiguous;
    resume fails closed instead of promising exactly-once execution. Local
    JSON files are not distributed durable storage. [Recovery](architecture/iterative-mission-workflow.md).
17. **How independent are the evaluation datasets?** References are kept
    separate from provider-visible objectives, and several scores use
    independent calculations. But splits and labels are largely author-created;
    R7's reserved-final cases are not independently reviewed or pristine
    domain-held-out data. [R7 report](../evals/reports/real_multimodal_r7_final_partial.md).
18. **Why separate component, scripted and end-to-end results?** They answer
    different questions: retrieval/detector quality, software wiring under
    prescribed decisions, and whether a real model completes missions. The
    scripted suite had **20/20** expected outcomes; R7 functionally completed
    **0/3** attempted cases. Neither number replaces the other.
    [Scripted](../evals/reports/multimodal_dev_v1.md),
    [R7](../evals/reports/real_multimodal_r7_final_partial.md).
19. **What failed in the real-generative campaign?** Only **3/6** cases were
    attempted; document retrieval missed answer-bearing text, a model made
    irrelevant visual calls, one analytics final JSON was malformed, and a
    grouped analytics case timed out. Native evidence existed but did not
    become supported findings. [R7 analysis](../evals/reports/real_multimodal_r7_final_partial.md).
20. **How did CPU resources affect results?** Local Qwen inference used a
    360-second request timeout; mission latencies for the three attempts were
    roughly **436–679 seconds**, and available-RAM/failure rules stopped the
    campaign. This is measured operational pressure, not an excuse to label
    unexecuted cases as passes. [R7 telemetry](../evals/reports/real_multimodal_r7_final_partial.md).
21. **What ran on AWS?** Temporary ECS Fargate tasks used an ECR image,
    read-only S3 manuals and CloudWatch logs. The successful manual CD smoke
    ran **Mock** inference; PDF retrieval and the Mock mission were separate
    paths. Bedrock live inference remains blocked. [Cloud closure](branch-reports/m6-8d-cicd-closure.md).
22. **What is the IAM/OIDC story?** A manually dispatched GitHub Actions job
    assumed a scoped AWS role using short-lived OIDC credentials instead of
    long-lived keys. The successful smoke validated positive-path access, not
    exhaustive negative-path IAM enforcement. [OIDC report](branch-reports/m6-8c-oidc-infrastructure.md),
    [CD closure](branch-reports/m6-8d-cicd-closure.md).
23. **What did Terraform adoption prove?** Existing development resources
    were imported to protected local state; a refreshed plan reported
    **zero changes** at that point. It did not prove future drift absence,
    complete teardown or a collaborative durable state backend.
    [Adoption report](branch-reports/m6-7c-terraform-adoption.md).
24. **What can you observe?** The API emits allow-listed structured JSON
    events with request/mission correlation, and representative CloudWatch
    queries were exercised on a Mock/S3 task. Some aggregate fields were
    blank, and failure paths, alerts and load behavior remain unvalidated.
    [CloudWatch report](branch-reports/m6-6-cloudwatch-observability.md).
25. **What would production deployment require?** First establish functional
    real-model success with independently reviewed cases. Then add durable
    jobs/checkpoints and index storage, authentication/TLS and ownership,
    operational failure-path tests, monitoring and cost controls, and load/
    recovery validation. None of those gates is satisfied by the current
    temporary smoke test. [Evaluation](evaluation-summary.md),
    [cloud limits](branch-reports/m6-8d-cicd-closure.md).

## Failure analysis: evidence → response → remaining work

| Failure or trade-off | Observed evidence and engineering response | Remaining work (proposal) |
| --- | --- | --- |
| Retrieval abstention | All five compared modes returned passages for the one unanswerable PDF case (**0/1 safe abstention**). RRF was selected for ranking in the final experiment, not as a sufficiency detector. [Comparison](branch-reports/m5-r4c-cross-encoder-reranking.md). | Independently label answerability and evaluate a calibrated abstention policy without turning reranker logits into unsupported confidence. |
| Reranker cost and ranking | Cross-encoder reranking preserved page recall but had **MRR@5 0.762 vs 0.905** and **934.83 vs 32.49 ms** warm mean versus RRF. It remains optional. [Report](branch-reports/m5-r4c-cross-encoder-reranking.md). | Test domain-specific ranking on a larger untouched set before reconsidering it. |
| Semantic abstention | Rules had **0/9** supported recall; Guarded V2 had **2/9** and **1/21** unsafe acceptances on a provisional set. The implementation retains only supported findings and records limitations on rejection/failure. [Held-out](branch-reports/m5-r3b6-semantic-heldout.md), [integration](branch-reports/m5-r3c-semantic-integration.md). | Independently review atomic claims, multi-passage support and false rejections under a new protocol. |
| VLM validity versus visual quality | The final small experiment had **23/30** schema-valid outputs but **0/12** decided anomaly recall and prompt-example reproduction. It was not promoted to trusted evidence. [VLM closure](branch-reports/m5-r6b-vlm-closure.md). | Redesign observation prompts/models and human scoring before any trusted visual integration; no retrospective test-set tuning. |
| Partial real-generative campaign | R7 attempted **3/6**, functionally completed **0/3**, and persisted one provider timeout. The campaign was closed at predefined RAM/failure stops rather than replayed or scored as complete. [R7 report](../evals/reports/real_multimodal_r7_final_partial.md). | New predeclared study of answer-bearing retrieval, atomic finalization, provider timeouts and independent outcome review. |
| Bedrock authorization | An offline-tested Converse adapter exists, but live inference remains blocked by authorization; the AWS smoke path used Mock. [Provider report](branch-reports/m6-s3-storage.md), [cloud closure](branch-reports/m6-8d-cicd-closure.md). | Resolve provider access and perform a separately approved bounded live smoke before claiming Bedrock compatibility. |

## Proposed future production roadmap — not implemented

1. **Functional reliability first:** predeclare a new real-generative protocol
   for answer-bearing passage retrieval, atomic claim generation, bounded
   schema finalization and timeout/resource behavior. Do not tune against
   the closed R7 reserved-final answers.
2. **Independent evaluation:** obtain human-reviewed claim/evidence labels,
   answerability and failure cases, plus genuinely unseen industrial visual
   assets. Measure functional completion, unsupported acceptance, false
   rejection, latency and cost with explicit denominators.
3. **Durable execution and storage:** choose a persistent index and checkpoint
   store, idempotent job queue, cancellation and ownership model; test crashes,
   retries and ambiguous in-flight work before claiming recovery guarantees.
4. **Security and observability:** add authentication/TLS, tenant ownership,
   least-privilege negative-path checks, retention/privacy review, failure-path
   metrics and actionable alerts. Treat AWS Budgets as alerts, not hard caps.
5. **Scale only after measurement:** separate heavy vision/LLM workers from
   the API if measured load requires it; validate concurrency, autoscaling,
   resource budgets, cost and teardown. Live Bedrock remains a separate
   authorization and validation gate.
