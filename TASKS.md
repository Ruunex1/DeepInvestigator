# DeepInvestigator AI — Task Tracker

This is the living implementation checklist for the project. I will update task
status, evidence, and next actions here whenever I work on the repository.

## Status legend

- `[ ]` Not started
- `[-]` In progress
- `[x]` Complete (with verification noted)
- `[!]` Blocked (with the reason noted)

## Current focus — M7 portfolio and demonstration

M0–M6 are closed within their documented scopes. M5 evaluation includes a
closed partial reserved-final real-generative campaign, not validated
autonomous investigation or production readiness. See the
[R7 final report](evals/reports/real_multimodal_r7_final_partial.md). M7 now
focuses on clear presentation and reproducible demonstration of existing work.

## M0 — Bootstrap

- [x] Inspect the existing repository and preserve any user-owned changes.
- [x] Initialize Python 3.12 packaging with `uv` and commit the lockfile.
- [x] Add the minimal runtime dependencies: FastAPI and an ASGI server.
- [x] Add development dependencies: pytest, Ruff, and mypy.
- [x] Implement `GET /health` with a typed, tested response.
- [x] Configure Ruff formatting and lint rules in `pyproject.toml`.
- [x] Configure mypy for the `src/` package.
- [x] Add pytest configuration and a health-endpoint test.
- [x] Add GitHub Actions CI to run install, lint, format check, type check, and tests.
- [x] Write a local quickstart in `README.md`.
- [x] Write an ADR for the modular-monolith and local-first architecture.
- [x] Run every available M0 validation command and record actual outcomes here.

## M1 — LLM baseline

- [x] Define typed domain contracts for missions, evidence, findings, tool results, and reports.
- [x] Create an LLM provider interface independent of Ollama and Bedrock.
- [x] Implement a mock provider for deterministic tests.
- [x] Implement a local Ollama adapter after confirming its current API.
- [x] Add minimal typed tool calling with bounded inputs and structured outputs.
- [x] Add initial mission API lifecycle endpoints.
- [x] Test provider errors, invalid tool arguments, and a mocked end-to-end mission.
- [x] Document and demonstrate one local live run.

## M2 — Retrieval and cited answers

- [x] Design document and chunk metadata: stable IDs, hashes, page/section references, and chunking version.
- [x] Implement safe, idempotent text-PDF ingestion.
- [x] Implement dense retrieval with an explicitly versioned embedding model and index configuration.
- [x] Return evidence IDs and source attribution from retrieval.
- [x] Build a small, versioned labeled retrieval dataset with development and held-out queries.
- [x] Measure and report Recall@k and MRR using actual results.
- [x] Define benchmark gold evidence independently from returned search results.
- [x] Add citation-correctness and missing-evidence tests.

## Dataset foundation (D0, bounded prerequisite for real visual evidence)

- [x] Verify the official MVTec AD source, licence, access requirements, and split description.
- [x] Add a versioned source registry, data card, and fictional factory-to-category mapping.
- [x] Add an opt-in local manifest adapter that creates opaque IDs and hashes from a manually acquired dataset.
- [x] Keep raw images, masks, original paths, and defect labels out of Git and agent-facing tools.
- [x] Acquire the selected MVTec AD categories locally and generate a restricted provenance manifest.

## M3 — Bounded investigation workflow

- [x] Define a persisted investigation state and mission status transitions.
- [x] Implement the explicit graph: validate → plan → select tool → execute → assess → finalize → validate citations → report.
- [x] Enforce configurable limits for steps, tool calls (initially 10), tokens, elapsed time, retries, and backoff.
- [x] Add cancellation, checkpointing, and resumption.
- [x] Treat retrieved content as untrusted data; test prompt-injection resistance.
- [x] Produce partial reports on budget exhaustion or recoverable failure.
- [x] Test interruption recovery, permanent validation failures, and provider outages.

## M4 — Multimodal evidence

- [x] Choose a public or synthetic industrial/technical dataset and document its license.
- [x] Implement an image-analysis tool with structured observations, confidence, model version, and spatial references where applicable.
- [x] Implement documented video frame/segment sampling with timestamps.
- [x] Store vision artifacts separately from prompts and evidence metadata.
- [x] Add task-appropriate vision evaluation metrics when labels are available.
- [x] Test that reports do not claim coverage beyond the analyzed image or video segments.

## M5 — Evaluation and reproducibility

The checkboxes below describe the historical deterministic simulation, not
completion of the broader M5 evaluation goals or validation of a real LLM.

- [x] M5-R1: freeze an offline actual-mission-service development baseline.
- [x] M5-R2a: expose bounded search on the default mission registry using the shared index.
- [x] M5-R2b: propagate native document evidence and structurally verify citations;
  local hardening tests cover atomic conflict handling and persistence.
- [x] M5-R2c: native populated-index deterministic evaluation and V2 baseline
  publication completed and integrated through PR #10.
- [x] M5-R3a: semantic-verifier contract, development cases and reliability
  metrics implemented; annotations and future verifier behavior require review.
- [x] M5-R3b.1: development-only input-dependent rule baseline implemented; no
  held-out performance is claimed.
- [x] M5-R3b.2a: reviewed and froze the synthetic held-out dataset for
  experimental use; annotation review was not independent human review and no
  held-out evaluation was performed. See the review report for hash, mapping,
  class distribution, loader limitation, and evaluation restrictions.
- [x] M5-R3b.2b: implemented the optional CPU MiniLM verifier and ran one
  36-case development evaluation. See the [branch report](docs/branch-reports/m5-r3b2b-minilm-nli.md).
  MiniLM is not promoted: unsafe acceptance increased from 0/24 to 1/24.
- [x] M5-R3b.3: implemented the optional pinned DeBERTa CPU verifier and ran one
  36-case development comparison. See the [branch report](docs/branch-reports/m5-r3b3-deberta-nli.md).
  DeBERTa ties MiniLM at 27/36 correct and 1/24 unsafe acceptances; neither is
  promoted, and the held-out split remains untouched.
- [x] M5-R3b.4b.1: implement the optional Ollama joint-evidence verifier,
  fixed local preflight and offline tests. Implementation preceded real inference;
  see the [implementation report](docs/branch-reports/m5-r3b4b1-ollama-semantic-offline.md).
- [x] M5-R3b.4b.2: user ran one frozen 36-case Ollama development evaluation
  above the 8 GiB RAM gate. See the [measured comparison](docs/branch-reports/m5-r3b4b2-ollama-semantic-dev.md):
  22/36 correct, 6/24 unsafe acceptances; do not promote the verifier.
- [x] M5-R3b.5a: replayed six predeclared hybrid policies against saved development
  predictions only. See the [offline simulation report](docs/branch-reports/m5-r3b5a-hybrid-simulation.md).
  No hybrid reduced MiniLM's unsafe acceptance. Do not implement the tested
  ensembles; retain MiniLM as the experimental neural candidate and Rules as
  the default verifier.
- [x] M5-R3b.5b-A/B: predeclared and evaluated an opt-in deterministic
  evidence-safety guard with MiniLM on the original development set and a
  frozen 30-case synthetic challenge. All acceptance gates passed; see the
  [paired report](docs/branch-reports/m5-r3b5b-b-evidence-safety-dev.md).
  Guarded MiniLM is only a subsequent held-out candidate; Rules remain default.
- [x] M5-R3b.5b-C1/C2: preserved the V1 evidence-only protocol deviation,
  predeclared a separate claim-aware V2 correction and completed one paired
  development evaluation. All frozen functional and development gates passed;
  see the [V2 report](docs/branch-reports/m5-r3b5b-c2-evidence-safety-v2-dev.md).
  V2 guarded MiniLM is the experimental held-out candidate; Rules remain the
  default. No production integration or further development tuning is planned.
- [ ] M5-R3b: evaluate a selected local verifier against independently reviewed cases.
  M5-R3b.6 completed the synthetic, public, author-reviewed **provisional**
  30-case held-out evaluation; it is not independently human-validated. See the
  [results](docs/branch-reports/m5-r3b6-semantic-heldout.md). V2 is an
  experimental R3c candidate; Rules remain default.
- [ ] Investigate pytest closed-stream logging anomaly observed in CI; the captured
  stdout handler is a hypothesis, not a confirmed root cause.
- [x] M5-R3c: integrate conservative Rules by default and opt-in experimental
  Guarded MiniLM V2 into mission citation gating, grounded summaries, and
  failure-aware reporting. See the [integration report](docs/branch-reports/m5-r3c-semantic-integration.md).
- [x] M5-R4a: add optional pinned CPU MiniLM retrieval embeddings to the shared
  index and run one PDF held-out comparison. Hashing stays default; re-indexing
  is required when changing encoders. See the [report](docs/branch-reports/m5-r4a-semantic-embeddings.md).
- [x] M5-R4b: integrate BM25 sparse and RRF hybrid modes into the shared retrieval
  service, with focused offline tests and one four-mode PDF comparison. Dense
  remains default. See the [report](docs/branch-reports/m5-r4b-hybrid-retrieval.md).
- [ ] Complete broader held-out, semantic-grounding, multimodal and reliability evaluation.

- [x] Create a versioned reference set of 20–30 missions, including ambiguity, missing evidence, failures, and injection attempts.
- [x] Define scoring rules and denominators for task success, citations, unsupported claims, tool success, latency, tokens, and estimated cost.
- [x] Compare LLM-only, retrieval, single-agent, and evidence-verification baselines under equivalent conditions.
- [x] Record models, prompts, seeds (where supported), dataset version, and configuration for every run.
- [x] Publish a reproducible evaluation report with real failures and limitations.

## Post-M5 — PDF-backed retrieval benchmark

- [x] Build a separate benchmark over the local technical manuals without changing `missions_v1.jsonl`.
- [x] Version the corpus manifest and PDF-backed reference missions.
- [x] Measure independent document, cross-document, machine-specific, and safe-abstention retrieval.
- [x] Publish actual PDF-backed results and limitations.

## M6 — Cloud deployment (only with explicit approval)

- [x] Add a no-provision, read-only S3 PDF source that feeds the existing local indexing pipeline.
- [x] Implement M6.2 local/S3 document-storage selection, storage ingestion, and offline tests.
- [x] Add an explicitly invoked, read-only S3 smoke-test command that requires explicit approval.
- [x] Run the user-approved, read-only M6.2 S3 validation against the existing manual prefix.
- [x] Implement M6.3a Bedrock Converse provider and validate it offline with mocked responses.
- [ ] M6.3b: live Bedrock inference is blocked pending AWS Support and separate validation approval.
- [x] Complete M6.4a local Docker packaging and validate build, health, Mock mission, mounted PDF retrieval, checkpoint volume, and graceful shutdown.
- [x] M6.4b: publish the locally built image to the private ECR repository and verify its remote digest.
- [ ] Verify image provenance and perform a clean, reproducible build tied to a known source commit.
- [x] M6.5: document the manually deployed ECS Fargate architecture and two user-reported successful smoke tests.
- [x] M6.6a–b: audit and user-reported CloudWatch Logs Insights validation.
- [x] M6.6c.1–c.7: local structured logging implementation, tests, privacy review, smoke test and documentation (see limitations in branch report).
- [x] M6.6: CloudWatch and observability completed within the documented local and AWS smoke-test scope.
- [x] M6.6d: offline application and AI metrics completed within the accepted selected-field oracle scope.
- [x] M6.6d.2: validate observability reliability corrections locally.
- [x] M6.6d.3: offline synthetic metrics aggregation, accepted with selected-field oracle limitations.
- [x] M6.6d.4: prepare a documentation-only Logs Insights query catalog; remote validation remains pending.
- [x] M6.6f: user-reported controlled Fargate validation of structured events; failure paths remain unvalidated.
- [x] M6.7a: complete the read-only Terraform infrastructure audit and migration strategy.
- [x] M6.7b: prepare local Terraform configuration and import documentation; no import or apply without separate approval. See [M6.7b report](docs/branch-reports/m6-7b-terraform-implementation.md).
- [x] M6.7c: import existing resources into protected local state and validate a refreshed zero-change plan; see [M6.7c report](docs/branch-reports/m6-7c-terraform-adoption.md).
- [x] M6.8b: Python, Docker, and Terraform CI; user reports all three jobs passed on GitHub Actions. See [CI report](docs/branch-reports/m6-8b-ci-pipeline.md) for local validation.
- [x] M6.8c.1: GitHub OIDC and scoped deployment IAM provisioned and converged, per human operator; later positive-path authentication and ECS authorization succeeded. See [OIDC report](docs/branch-reports/m6-8c-oidc-infrastructure.md).
- [x] M6.8c.2: implement and locally validate the manual CD workflow and bounded smoke entrypoint. See [CD report](docs/branch-reports/m6-8c-cd-workflow.md).
- [x] M6.8c.3: operator-reported OIDC and temporary Fargate deployment validation passed; negative-path IAM enforcement remains untested.
- [x] M6.8d: close M6.8 CI/CD within the validated smoke-test scope; see [closure report](docs/branch-reports/m6-8d-cicd-closure.md).
- [ ] Choose and document the persistence and compute architecture after evaluating cost and operational trade-offs.
- [ ] Verify current AWS pricing, Free Tier eligibility, and regional model availability.
- [ ] Produce a cost estimate and IaC plan before provisioning.
- [ ] Implement least-privilege IAM, resource tags, log retention, application limits, and teardown instructions.
- [x] GitHub OIDC-based deployment authentication: operator reports successful role assumption.
- [-] Run an approved deployment smoke test and verify teardown: temporary task stopped and zero running tasks reported; complete infrastructure teardown remains unverified.

## M7 — Portfolio handoff

- [x] M7.1: complete a read-only portfolio readiness audit and identify the evidence boundaries.
- [x] M7.2: publish a professional English README and preserve detailed setup notes in a linked guide; relative links, commands, claims, UTF-8, Markdown structure, and whitespace checked without running the demo.
- [x] M7.3: publish as-built architecture and workflow Mermaid diagrams; source paths, feature defaults, links, claims, UTF-8, and whitespace reviewed. Rendering remains unverified without a local Mermaid renderer.
- [x] M7.4: validate the locked Mock quickstart in a clean tracked-source export with M7 documentation overlaid; document observed output, scripted evidence walkthrough, local API checks, and limitations in [demo guide](docs/demo.md). This was not a literal fresh clone. Temporary resources were removed.
- [x] M7.5: publish [portfolio evaluation summary](docs/evaluation-summary.md) with separate component, scripted, real-generative and infrastructure tiers, measured trade-offs, source links and explicit limitations; validate claims, links, UTF-8, Markdown and whitespace without new evaluation.
- [x] M7.6: publish [career and interview guide](docs/interview-guide.md) with scoped pitches, resume/LinkedIn copy, 25 implementation-grounded Q&A, failure analysis and a clearly proposed roadmap; verify claims, links, UTF-8, Markdown and whitespace.
- [ ] M7.7: verify the fresh-clone demo, documentation, limitations, and final release.

## Change log

| Date | Update | Evidence |
| --- | --- | --- |
| 2026-12-01 | Created the project task tracker from `AGENTS.md`; M0 is the active milestone. | Repository currently contains only `AGENTS.md` and an empty `README.md`. |
| 2026-12-01 | Began M0. Confirmed the repository contains only the brief and empty README; installed `uv` after it was absent. | Local Python 3.10.4 is present; the project will declare and provision Python 3.12 through uv. |
| 2026-12-01 | Completed M0: Python 3.12.16 uv environment, locked dependencies, FastAPI health endpoint, quality configuration, test, CI, quickstart, and ADR. | `uv sync --locked --all-groups` succeeded; `ruff check .`, `ruff format --check .`, and `mypy src` passed; `pytest` passed (1 test). Pytest emitted one third-party Starlette deprecation warning. |
| 2026-12-01 | Completed the requested Git handoff. | `chore/m0-bootstrap` was fast-forward merged into local `main` after three M0 commits: `da1a346`, `4d3effd`, and `da48b1a`. No remote push was performed. |
| 2026-12-01 | Began M1 on `feat/m1-llm-baseline`. | Verified Ollama's current `/api/chat` contract from official documentation; implementation will default to a deterministic local mock. |
| 2026-12-01 | Completed M1 on `feat/m1-llm-baseline`. | `ruff check .`, `ruff format --check .`, and `mypy src` passed; `pytest` passed (9 tests). `scripts/demo_m1.py` completed a mock mission with an allow-listed tool call. |
| 2026-12-01 | Added Windows uv troubleshooting to the quickstart. | Verified the installed executable is under the current user's WinGet package directory; newly opened terminals receive the updated PATH. |
| 2026-12-01 | Completed M2 on `feat/m2-retrieval`. | Retrieval tests passed; the synthetic `retrieval-v1` benchmark measured Recall@2 = 1.0 and MRR = 1.0. These results apply only to the small synthetic dataset. |
| 2026-12-01 | Merged M1 into local `main`. | Fast-forward merged `feat/m1-llm-baseline` after commits `57ea4cc`, `ec2a74c`, and `0ad9d77`; no remote push was performed. |

| 2026-12-01 | Began bounded D0 real-data preparation on `feat/m2-retrieval`. | Official MVTec AD source reviewed: CC BY-NC-SA 4.0, manual MVLogin download; no raw data was downloaded. |

| 2026-12-01 | Completed D0 real-data integration foundation. | `ruff check .`, scoped format check, and `mypy src` passed; `pytest` passed (17 tests). The MVTec manifest adapter was verified with `--help`; no data download occurred. |

| 2026-12-01 | Validated the local MVTec AD acquisition. | Generated ignored `mvtec_ad_assets.private.json`: 1,001 assets across bottle, cable, and metal_nut (653 train; 348 test). |

| 2026-12-01 | Corrected the M2 benchmark's gold-evidence definition. | An unrelated-query regression now scores Recall@2 and MRR as 0.0 instead of raising `StopIteration`; focused tests, lint, typing, and the benchmark passed. |

| 2026-12-01 | Merged M2 into local `main`. | Fast-forward merged `feat/m2-retrieval` at `4cc7a8c` after the M2 retrieval, real-data provenance, and documentation commits; no remote push was performed. |

| 2026-12-01 | Completed M3 on `feat/m3-investigation-workflow`. | Manual API smoke test completed a mission through all eight stages; `ruff check .`, `mypy src`, and `pytest` passed (22 tests). |
| 2026-12-01 | Merged M3 into local `main`. | Fast-forward merged `feat/m3-investigation-workflow` at `7f73a91` after the tested workflow and documentation commits; no remote push was performed. |
| 2026-12-01 | Completed M4 on `feat/m4-multimodal-evidence`. | A controlled opaque-ID image tool, timestamped video-sampling plan, artifact isolation, and coverage tests passed. The actual local MVTec bottle baseline achieved precision 0.8333 and recall 0.0794 (83 test images); its poor recall is documented as a limitation. |
| 2026-12-01 | Merged M4 into local `main`. | Fast-forward merged `feat/m4-multimodal-evidence` at `54ea3c5` after the tested vision baseline and documentation commits; no remote push was performed. |
| 2026-12-01 | Completed M5 on `feat/m5-evaluation`. | A 24-mission versioned set and held-out baseline run recorded retrieval task success of 5/8 (62.5%) versus the no-evidence mock at 2/8 (25.0%); citation verification removed the observed unsupported retained claim. |
| 2026-12-01 | Merged M5 into local `main`. | Fast-forward merged `feat/m5-evaluation` at `55b537f`, including the local rerun's refreshed latency measurements; no remote push was performed. |
| 2026-12-02 | Completed the separate PDF-backed evaluation on `feat/pdf-backed-evaluation`. | Fresh indexing of the three local manuals measured held-out evidence Recall@5 = 7/8 (87.5%), complete-evidence rate = 6/8 (75.0%), and safe abstention = 0/1. The synthetic M5 benchmark was not modified. |
| 2026-12-02 | Merged the PDF-backed benchmark into local `main`. | Fast-forward merged `feat/pdf-backed-evaluation` at `f8ebd06`; no remote push was performed. The local technical PDFs remain untracked. |
| 2026-12-02 | Added limited M6 S3 document-source groundwork. | The PDF benchmark can list and download PDFs from a configured bucket/prefix using read-only boto3 calls before its existing local indexing. Unit tests used a fake client; no live AWS or S3 call was made. |
| 2026-12-02 | Implemented M6.2 S3 storage integration on `feat/m6-s3-storage`. | Local storage remains default; the S3 adapter lists, checks, and reads only PDFs under a configured prefix. Fake-client tests cover pagination, missing objects, access denial, connection failures, and local/S3 identifier equivalence. The live smoke test was added but not executed. |
| 2026-12-02 | Completed the user-approved M6.2 live S3 validation. | The private prefix listed all three manuals; `manual_A_rev2.pdf` matched its local SHA-256 and produced the same document/evidence IDs and page references through the S3-backed API. Added `boto3[crt]` because AWS CLI `aws login` credentials require CRT support. No S3 writes, IAM changes, or infrastructure changes occurred. |
| 2026-12-02 | Recorded M6.2 verification technical debt. | The passing test suite emitted an upstream Starlette/httpx deprecation warning and a managed-workspace pytest-cache permission warning; both are documented in the M6.2 report for later maintenance. |
| 2026-12-02 | Merged M6.2 S3 storage into local `main`. | Fast-forward merged `feat/m6-s3-storage` at `1e36335`; no remote push was performed. |
| 2026-12-02 | Ran one user-approved Bedrock invocation smoke test. | The `Converse` request reached Bedrock in `eu-north-1` but returned `ValidationException: Operation not allowed` for `openai.gpt-oss-120b-1:0`. No output or token usage was returned; no AWS resource was modified. |
| 2026-12-02 | Completed M6.3a Bedrock provider implementation offline on `feat/m6-3a-bedrock-provider`. | Added typed Converse conversion, tool-use/tool-result integrity, explicit retry ownership, provider observability, configuration, and mocked no-network tests. M6.3b live validation remains blocked pending AWS authorization and explicit approval. |
| 2026-12-02 | Documented an M5 evaluation-output workflow incident. | A local timing update was overwritten by the runner's tracked default output during M6.3a validation; future exploratory runs must use an ignored `data/processed/` output path. |
| 2026-12-03 | Added M6.4a Docker packaging on `feat/m6-4a-docker-packaging`. | The local offline pytest suite passed (51 tests). Container validation is pending: the Docker client could not connect to `//./pipe/docker_engine`. M6.4b and M6.3b remain unverified. |
| 2026-12-03 | Validated M6.4a locally after Docker Desktop started. | The image built; health, Mock mission, read-only PDF retrieval, checkpoint recovery in a replacement container, and clean shutdown passed. Image size: 210,750,205 bytes; cached rebuild: 2.99 s. M6.3b and M6.4b remain pending. |
| 2026-12-03 | Documented targeted M6.4a validation cleanup. | The branch report names only the two stopped test containers and their dedicated checkpoint volume; volume removal deletes the stored mission data. |
| 2026-12-03 | Closed M6.4b using the user-provided manual ECR publication results. | Private `deepinvestigator` repository in `eu-north-1`; tag `ff74327`, digest `sha256:e1a7b0bcd5df2d48b46020bce6d3967595692c53949bd36afeb072d31b7d53e3`. Source provenance remains unverified; see the ECR report. |
| 2026-12-04 | Closed M6.5 manual ECS Fargate smoke-test milestone based on user-supplied results. | Two tasks stopped cleanly after infrastructure and application checks; no AWS calls were made during documentation. M6.3b remains blocked; M6.6 is pending. |
| 2026-12-04 | Documented M6.6b user-reported Logs Insights exercises and M6.6c local structured logging. | Local Mock/PDF smoke test emitted 13 JSON events; new events remain unverified on Fargate. M6.6d and M6.6f remain pending. |
| 2026-12-04 | Corrected M6.6d.2 telemetry failure coverage and provider grouping. | Offline regressions cover unexpected provider and ingestion failures, final checkpoint failure and normalized provider labels; no AWS requests or metrics aggregation. |
| 2026-12-07 | Closed M6.6d.3 offline metrics with user-accepted validation limits. | A 50-record synthetic fixture covers seven metric families; 178 of 707 aggregate leaf paths were independently verified, with 529 unverified paths retained as a known limitation. |
| 2026-12-07 | Prepared the M6.6d.4 Logs Insights query catalog. | Syntax was checked against official AWS documentation; queries have not been run against the new structured events in CloudWatch. |
| 2026-12-07 | Closed M6.6 within the user-reported AWS runtime and CloudWatch validation scope. | One Mock/S3 Fargate smoke test and four representative query exercises succeeded; blank aggregate fields and all remaining limitations are documented in the consolidated report. M6.3b remains blocked; M6.7 has not started. |
| 2026-12-07 | Completed M6.7a Terraform infrastructure audit and migration strategy. | Read-only audit; Terraform 1.17.2 windows_amd64 installation and local lifecycle exercise success were reported by the developer. M6.7b is the next step; no AWS or Terraform operations were run during this documentation. |

## Repository handoff

- [x] Finalize M0 documentation and CI in a separate commit.
- [x] Merge the reviewed M0 branch into `main`.

## M5-R4c ? Advanced RAG completion

- [x] Optional pinned local cross-encoder in the shared retrieval pipeline; defaults unchanged.
- [x] Offline integration/failure/provenance/checkpoint tests and one final five-mode PDF comparison.
- [x] Document measured trade-offs and limitations in the [R4c report](docs/branch-reports/m5-r4c-cross-encoder-reranking.md).
- Reranking is not the recommended default: no coverage gain, worse MRR and higher latency on this split. Generalization and abstention remain unresolved.

## M5-R5a - System evaluation

- [x] Offline real API/native retrieval/production Rules evaluation with 12 development cases.
- [x] Separate references, independent metrics, provenance, fresh ignored outputs and focused tests.
- [x] Deterministic baseline: technical 11/12; functional 7/12; expected answers 3/8.
- [x] Later real-LLM experimental campaigns completed in R5b/R5c; independent review remains pending.

See [branch report](docs/branch-reports/m5-r5a-system-evaluation.md) for reproduction and limitations.

## M5-R5b/R5c - Completed experimental implementation/evaluation

- [x] Native Qwen tool calling and structured final-output smoke validation.
- [x] Eight-mission real-01/real-02 campaigns, provenance and comparative analysis.
- [x] Investigation/diagnostic registry policy and UTF-8 checkpoint correction.
- [x] Experimental closure: recall 3/9 -> 7/9; complete page sets 2/7 -> 5/7.
- [x] Document zero accepted findings in both campaigns; no functional-success claim.
- [ ] Independent human annotation; functional metrics remain pending.
- Report: [R5b/R5c experimental benchmark](docs/branch-reports/m5-r5b-real-llm-evaluation.md).

## M5-R6a - Industrial anomaly detection experimental closure

- [x] Typed interchangeable detector contract, historical luminance compatibility and optional CPU vision extra.
- [x] Bounded local-only ResNet-18 PatchCore-style detector; synthetic tests and real CPU pilot.
- [x] One frozen normal-only fit/calibration campaign across Bottle, Cable and Metal Nut.
- [x] Audit 696/696 predictions, zero operational failures; independently recompute image metrics and pixel denominators.
- [x] Document approximate pixel scores as recorded, not independently reconstructed full-map metrics.
- [x] Select PatchCore as the experimental specialized CV candidate for R6e; preserve production defaults.
- [x] Resolve historical CRLF checkout validation via explicit allowlisted LF text views; retain raw-byte contracts and hashes. Full offline suite: 536 passed, 3 skipped; 1,370 protected files unchanged.
- [ ] R6e multimodal integration and independently reviewed domain/generalization evaluation (not part of R6a).
- Report: [R6a closure](docs/branch-reports/m5-r6a-industrial-anomaly-detection.md).

## M5-R6b — Local visual observation experimental closure

- [x] Typed interchangeable visual observation contracts and metadata-isolated service.
- [x] Optional pinned local SmolVLM2-500M adapter and bounded resident CPU worker.
- [x] Frozen 30-image automatic-only evaluation; preserve labels outside inference.
- [x] Isolate healthy request-level output rejection without retries or schema repair.
- [x] Independently audit both executions: final 30 attempted, 23 valid, seven schema failures;
  decided anomaly recall 0/12; human semantics not evaluated.
- [x] Document example reproduction and reject promotion to trusted visual evidence.
- [ ] Production multimodal integration and independently reviewed semantic/generalization
  evaluation remain outside this experimental closure.
- Report: [R6b closure](docs/branch-reports/m5-r6b-vlm-closure.md).

### R7 backlog

## M5-R6c/R6d structured analytics

- [x] Defer R6c Video Understanding: no actual video dataset or validated temporal use case exists; no video-derived claims are authorized.
- [x] R6d.1: deterministic, offline, versioned synthetic operational CSV foundation with validation and manual-aligned limits.
- [ ] R6e: integrate reviewed analytics evidence into missions; private answers remain inaccessible to tools.
- [x] R6d.2: isolated in-memory SQLite ingestion, typed read-only record and statistical analytics, bounded provenance and offline reference tests; no agent integration.
- [x] R6d.3: opt-in native query_dataset and calculate_statistics adapters with strict schemas, sanitized failures, isolated-registry tests and provenance; default mission registry unchanged.
- [x] R6d.4: 25-case independent CSV-reference tool evaluation, closure audit, CI-safe fixtures and publication inventory; R6c remains deferred.

- [ ] Atomic claim generation.
- [ ] Contextual retrieval and evidence selection.
- [ ] Multi-passage semantic verification.
- [ ] Verifier diagnostics and confidence/margin observability.
- [ ] Independent human review and heldout evaluation.
- [ ] Evaluator optional-confidence normalization.

## M5-R6e.1 bounded iterative workflow

- [x] Opt-in iterative tool selection with provider-neutral conversation ordering; legacy default retained.
- [x] Bounded rounds, shared budgets, charged failures and conservative checkpoint continuation.
- [x] Offline scripted/native-tool regressions and historical workflow compatibility checks.
- Architecture and limitations: [iterative workflow](docs/architecture/iterative-mission-workflow.md).
- Analytics and PatchCore mission integration remain deferred.

## M5-R6e.2 typed evidence foundation

- [x] Optional discriminated document/analytics/visual provenance; legacy document serialization retained.
- [x] Native execution collectors with atomic validation, deterministic IDs and immutable conflict rejection.
- [x] Fail-closed non-document semantic verification boundary; no mission tool registration.
- [x] Targeted R6e.1 call-ID, capacity, cursor, finalization and legacy retry corrections.
- Architecture: [typed evidence](docs/architecture/multimodal-evidence.md).
- Remaining: mission integration and R6e.4 modality-specific verification; no numerical/visual finding promotion yet.

## M5-R6e.3 native multimodal mission integration

- [x] Explicit opt-in MissionSettings and one-time application backend composition.
- [x] Native query_dataset/calculate_statistics and opaque-ID inspect_image integration.
- [x] Single execution with bounded validated provider observations/evidence IDs and atomic promotion.
- [x] Real existing factory dataset validation, API composition and deterministic PatchCore regressions.
- [x] Preserve fail-closed numerical/visual finding policy; no cross-dataset association.
- Configuration: [multimodal composition](docs/architecture/multimodal-mission-composition.md).
- Remaining: R6e.4 verification; live vision requires approved weights and calibrated persisted bank.

## M5-R6e.4 deterministic verification and grounded reporting

- [x] Additive typed document/analytics/visual claims; legacy serialization preserved.
- [x] Snapshot-bound deterministic verification, bounded float tolerance and exact integer checks.
- [x] Server-rendered numeric/visual prose and limitations; no free-text or mixed-modality bypass.
- [x] Self-contained temporary FactoryAnalytics CI fixtures and explicit separate local-data validation.
- [x] Per-observation evidence IDs and application-failure backend cleanup.
- Architecture: [modality verification](docs/architecture/modality-verification.md).
- Remaining R6e.5: versioned end-to-end evaluation and actual metrics; no causal relationships or diagnoses.

## M5-R6e.5 scripted integration evaluation and closure

- [x] Versioned 20-mission development suite with references separate from provider scripts.
- [x] Actual application/PDF/native analytics/tools/verification/report execution with independent CSV oracle.
- [x] Two deterministic final evaluations; explicit metric denominators, fault/abstention strata and latencies.
- [x] Read-only R6a artifact inventory and one successful native CPU PatchCore smoke, separate from scripted metrics.
- [x] Public sanitized reports, reproduction commands and PR 29 scope audit.
- Evaluation: [multimodal development v1](evals/reports/multimodal_dev_v1.md).
- Closure: [R6e audit](docs/branch-reports/m5-r6e-multimodal-closure.md).
- R7 retains real generative evaluation, independent annotation and generalization validation.

## M5-R7.1 final real multimodal evaluation preparation

- [x] Branch, split 12-case objectives/references, offline runner and typed iterative finalization.
- [x] Read-only local metadata inventory for pinned MiniLM, factory, PDFs and PatchCore weight/banks.
- [x] Local Qwen digest and approved private bottle catalog/asset ID identified; real development artifacts recorded.
- [x] Review the partial development campaign and corrected smoke; freeze R7.3 protocol with limitations disclosed.
- Protocol and blockers: [R7.1 preparation](docs/branch-reports/m5-r7-1-final-evaluation-preparation.md).

## M5-R7.2c targeted reliability correction

- [x] Preserve original development-01 artifacts; document aliased request/response traces and recoverable checkpoints.
- [x] Snapshot new per-case traces; reuse valid assessment candidates; bound schema-only conversion and reserve finalization capacity.
- [x] Clarify native analytics count/unit guidance and sanitized validation feedback.
- [x] Add development-only `--case-id` smoke selection and label its output separately from full metrics.
- [x] Run and review one `dev_doc_a` real smoke; do not present it as a complete development rerun.

## M5-R7.2g semantic runtime integration

- [x] Reproduced complete-app Torch inter-op initialization conflict without Qwen.
- [x] Coordinated one-time CPU inter-op policy across embeddings, PatchCore and NLI; retained fail-closed diagnostics.
- [x] Fresh composed runtime initialized native components and returned an explicit semantic verdict for the saved claim.
- [x] Eight requested focused regression files, optional-ML-import denial, Ruff, mypy, formatting and whitespace checks passed.
- [x] Document the saved supported claim's `insufficient_evidence` verdict as a semantic false-rejection candidate; do not tune thresholds for it.
- [x] Freeze the final protocol and interpretation rules after agent-assisted development review; independent human annotation remains unavailable and must not be claimed.
- [x] Run and close the reserved-final campaign as partial: three attempts, two technical completions, one persisted provider failure, three unexecuted; no replay.
- [x] Final full offline suite once: 782 passed, 3 skipped; lint, mypy, scoped formatting, whitespace and historical compatibility passed.

## M5-R7.3 partial final campaign and R7.4 closure

- [x] Preserve both R7.3 invocations and their predefined RAM/failure stops; audit three unique results against individual checkpoints and frozen hashes.
- [x] Score attempted cases against frozen references with explicit denominators, null undefined metrics and AI-assisted-review disclosure.
- [x] Publish [partial R7 final report](evals/reports/real_multimodal_r7_final_partial.md); no unexecuted visual/combined/abstention results or detector-generalization claim.
- [x] Run the full offline suite once for closure, Ruff lint, scoped formatting, mypy and Git whitespace checks; all passed (three skips in suite).
- [x] Prepare exact PR 30 scope while excluding unrelated worktree changes and ignored private outputs.
- [x] Close M5 as evaluation evidence, not production readiness; transition to M7 portfolio documentation and case study.
