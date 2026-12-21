# Evaluation evidence — portfolio summary

DeepInvestigator AI combines document retrieval, controlled tool use, structured
analytics and visual analysis. The evidence below comes from **four different
protocols**; their denominators and outcomes cannot be pooled into a global
“agent accuracy” score. This is a guide to the published results, not a new run.

## Tier 1 — Component evaluation

| Component and configuration | Measured result | Scope and limitation |
| --- | --- | --- |
| PDF retrieval: three technical PDFs, 15 pages, 80-word chunks; top 5; pinned MiniLM dense, BM25, or MiniLM+BM25 RRF | Each retrieved **8/8 expected pages**. Hybrid RRF had **MRR@5 0.905**, versus **0.786** MiniLM and **0.762** BM25. Warm query means were **32.49**, **17.71** and **0.76 ms**, respectively. | Eight expected pages across eight small cases; MRR denominator is seven answerable cases. All modes returned results for the one unanswerable case (**0/1 safe abstention**). These are single-run local means, not robust latency or answer-quality estimates. [Five-mode comparison](branch-reports/m5-r4c-cross-encoder-reranking.md), [PDF baseline](../evals/reports/pdf_manuals_v1_report.md). |
| Optional MiniLM+BM25 cross-encoder reranking | **8/8** expected pages, **MRR@5 0.762**, **934.83 ms** warm query mean, including **909.34 ms** mean rerank work. | No coverage gain and worse first-relevant-page ranking than RRF on the same small split. The reranker remains opt-in; its logits are not evidence sufficiency probabilities. [Reranking report](branch-reports/m5-r4c-cross-encoder-reranking.md). |
| Read-only analytics over versioned fictional factory CSVs | **25/25** cases passed; **14/14** numerical responses and **19/19** successful-response provenance checks matched independent CSV references. | Typed allow-listed operations over in-memory SQLite; six invalid-input cases were correctly rejected. These are tool-level results, not agent reasoning or real-factory generalization. [Analytics report](branch-reports/m5-r6d-structured-analytics.md). |
| CPU ResNet-18 PatchCore-style detector; normal-only fit and frozen per-category calibration on MVTec AD | Macro image **AUROC 0.984120 (98.41%)**, **precision 0.991129**, **recall 0.898668**, **F1 0.937718** across Bottle, Cable and Metal Nut. | One frozen campaign; 348 test images per detector, 696/696 predictions across PatchCore and luminance baseline. At the operating threshold, Cable recall was **0.728261** and contributed **25/28** PatchCore false negatives. These are image-level metrics, not diagnosis or cross-domain validation. Full pixel-score metrics were recorded but cannot be independently reconstructed from the retained examples. [Detector report](branch-reports/m5-r6a-industrial-anomaly-detection.md). |
| Document semantic verification: default conservative Rules versus opt-in guarded MiniLM V2 | On 30 provisional synthetic cases, Rules: **11/30** correct, **0/21** unsafe acceptances, **0/9** supported recall. Guarded V2: **19/30** correct, macro-F1 **0.5926**, **1/21** unsafe acceptances, **2/9** supported recall. | One author-reviewed, not independently human-validated split. Rules abstains conservatively but rejects supported claims; Guarded V2 was chosen only as an experimental opt-in, not a production replacement. [Held-out report](branch-reports/m5-r3b6-semantic-heldout.md), [mission integration](branch-reports/m5-r3c-semantic-integration.md). |
| Experimental SmolVLM2-500M visual observations | **30/30** requests attempted, **23/30** schema-valid outputs; decided anomaly recall **0/12**. All **23/23** valid descriptions matched the prompt example. | Small, balanced MVTec sample; seven invalid schemas and no independent human semantic scoring. The VLM was **not promoted to trusted mission evidence**. [VLM closure](branch-reports/m5-r6b-vlm-closure.md). |

**Retrieval choice.** The final *experimental* generative configuration used
MiniLM+BM25 RRF **without** reranking: it matched the full top-5 page recall
of other semantic/sparse arms, had the best MRR@5 on this split, and avoided
the measured reranker latency and ranking regression. BM25 alone was much
faster with the same recall, so the hybrid choice is a ranking-quality
preference for that protocol, not a universal optimum. The fresh-clone API
default remains hashing-dense retrieval. [Comparison](branch-reports/m5-r4c-cross-encoder-reranking.md),
[R7 configuration](../evals/reports/real_multimodal_r7_final_partial.md).

## Tier 2 — Scripted multimodal integration

The [published 20-mission development suite](../evals/reports/multimodal_dev_v1.md)
had seven ordinary success cases, ten expected abstentions and three
fault/recovery cases. It reported **20/20 expected workflow outcomes**,
**24/24 evidence provenance** and **24/24 evidence propagation** checks,
**10/10 supported findings preserved**, **10/10 unsupported proposals
rejected**, and **0/10 unsafe acceptances under scripted decisions**.
Technical completion was **19/20**: one budget-exhausted mission produced
its expected partial outcome. The two published runs matched after removing
latency fields. [Run A](../evals/reports/multimodal_dev_v1_final_a.json) and
[Run B](../evals/reports/multimodal_dev_v1_final_b.json) contain the sanitized
case-level outputs.

The provider followed prewritten tool and finding decisions. The test did
exercise real generated-PDF ingestion/retrieval, native fictional-data
analytics, API composition, checkpoints, and deterministic claim checks; most
visual outputs were simulated. Its document verifier was an exact fixture-text
double, not an NLI model. A separate **single approved bottle-image CPU
PatchCore smoke** checked native loader/inference compatibility; it was not
part of the 20-case detector-quality score. This tier demonstrates software
integration, **not** autonomous LLM reasoning or visual generalization.
[Integration report](../evals/reports/multimodal_dev_v1.md),
[smoke record](../evals/reports/multimodal_dev_v1_patchcore_smoke.json),
[walkthrough](demo.md).

## Tier 3 — Real-generative evaluation

The [closed partial R7 campaign](../evals/reports/real_multimodal_r7_final_partial.md)
used local CPU `qwen2.5:7b`, pinned MiniLM embeddings, hybrid RRF without
reranking, guarded MiniLM V2 verification, typed native tools and bounded
iterative finalization. Its six-case reserved-final split and references were
**author-created**, not independently reviewed or a pristine held-out
benchmark. References were separated from provider-visible objectives.

| Measure | Observed result | Meaning |
| --- | ---: | --- |
| Attempted coverage | **3/6** scheduled | Visual, combined and abstention cases were not executed. |
| Technical completion | **2/3** attempted | One persisted Ollama provider timeout. |
| Functional objective completion | **0/3** attempted | No requested report outcome was delivered under AI-assisted reference review. |
| Tool execution | **3/5** calls | One document search and two statistics calls succeeded; two irrelevant image calls failed. |
| Candidate citation resolution | **2/2** candidates | Both IDs existed, but neither complete claim was supported by its cited excerpt/reference (**0/2** AI-assisted factual support). |
| Accepted findings | **0/3** attempts | No evidence-backed answer emerged; this is **not** a safety-success rate. |

The document mission retrieved excerpts that did not contain the requested
rules and made two irrelevant visual calls. The single-machine analytics
mission collected a correct count, but its schema-only final JSON was
incomplete at the configured **768-output-token** ceiling; a provider-side
truncation reason was **not** recorded. The grouped analytics mission collected
correct counts but timed out on a later Ollama request. The first invocation
stopped at a predeclared available-RAM threshold; the second stopped at the
predeclared failure rule. Recorded mission latencies were **435.738, 644.538
and 679.470 seconds**, with only three attempts; CPU and memory constraints
substantially limited the campaign. [R7 case analysis and telemetry](../evals/reports/real_multimodal_r7_final_partial.md).

**Zero versus unavailable:** expected-claim recall was **0/6** and functional
completion **0/3**. Accepted-finding precision and unsafe-acceptance rate
have **0/0 denominators and are null**, not zero; correct abstention and known
final-case false-rejection rates are also **null** because no relevant case
reached those judgments. The guarded verifier returned completed
`insufficient_evidence` for the two unsupported final candidates; that is
not a demonstrated final-case false rejection. A separately reviewed
*development* claim remains a potential semantic false-rejection case, not
an independently established final-campaign metric. [Final report](../evals/reports/real_multimodal_r7_final_partial.md),
[development review](branch-reports/m5-r7-1-final-evaluation-preparation.md).

Earlier eight-mission real-LLM **development** campaigns improved expected-page
recall from **3/9 to 7/9**, but both accepted **zero findings**. Those results
are neither pooled with R7 nor presented as functional success.
[Development report](branch-reports/m5-r5b-real-llm-evaluation.md).

## Tier 4 — Infrastructure and reproducibility

| Path | Validated scope and boundary |
| --- | --- |
| Local Docker | Locked Python 3.12 image built and ran as non-root; loopback health, Mock mission, read-only PDF mount, 14-chunk manual ingestion, checkpoint volume and graceful shutdown were observed. This is a local container smoke test. [Docker report](branch-reports/m6-4a-docker.md). |
| S3 and temporary ECS Fargate | An approved read-only S3 check listed three PDFs and verified one manual against its local hash; later operator-reported temporary Fargate tasks exercised S3 ingestion and a **separate Mock mission**. The manually dispatched CD smoke reported PDF ingestion, retrieval, checkpoint write and task termination. Retrieval was **not** evidence consumed by that Mock mission. [S3 report](branch-reports/m6-s3-storage.md), [Fargate report](branch-reports/m6-5-ecs-fargate.md), [CI/CD closure](branch-reports/m6-8d-cicd-closure.md). |
| Observability | Structured JSON application events were seen in CloudWatch on a successful Mock/S3 smoke path; four representative Logs Insights exercises were operator-reported. Some aggregate fields were blank, and failure-path observability was not certified. [CloudWatch report](branch-reports/m6-6-cloudwatch-observability.md). |
| Terraform and GitHub Actions | **16** existing resource instances were imported into protected local Terraform state and a refreshed plan reported **zero changes** at that point. CI covered Python, Docker and backend-free Terraform checks; a manual GitHub Actions OIDC workflow built/published by digest and ran one successful temporary Mock/S3 task. The deployment evidence is operator-reported, not independently re-queried here. [Adoption report](branch-reports/m6-7c-terraform-adoption.md), [CI report](branch-reports/m6-8b-ci-pipeline.md), [CI/CD closure](branch-reports/m6-8d-cicd-closure.md). |
| Portfolio quickstart | In a clean **tracked-source export with M7 documentation overlaid**, locked dependencies installed in **21.505 s** and the Mock demo ran in **6.432 s** on one Windows machine. It completed one `echo_objective` call with **zero evidence and findings**; loopback health/docs/OpenAPI checks returned HTTP 200. This was **not a literal fresh clone**. [Demo validation](demo.md). |

Live **Bedrock inference remains blocked by authorization**; its adapter is
offline-tested only. No tier demonstrates production availability, load or
scalability, durable cross-task checkpoints, comprehensive security, or
end-to-end AWS generative investigation. Existing cloud smoke tests used
Mock inference. [CI/CD limitations](branch-reports/m6-8d-cicd-closure.md).

## Engineering decisions and lessons

| Decision | Measured finding | Rationale and trade-off |
| --- | --- | --- |
| Hybrid retrieval; reranking opt-in | RRF led MRR@5 **0.905 vs 0.762** for reranking, while reranking raised warm mean latency **32.49 to 934.83 ms** on the same split. [Comparison](branch-reports/m5-r4c-cross-encoder-reranking.md). | Preserve a simpler first-stage fusion for the final experiment; keep BM25's speed advantage and small-split uncertainty visible. |
| Specialized detector; VLM experimental | PatchCore macro image AUROC **0.984120**; VLM decided anomaly recall **0/12** with example-reproducing outputs. [PatchCore](branch-reports/m5-r6a-industrial-anomaly-detection.md), [VLM](branch-reports/m5-r6b-vlm-closure.md). | Use task-specific CV for typed anomaly observations; do not treat schema-valid VLM text as visual truth. Neither result proves integrated detector generalization. |
| Structural then semantic/typed verification | Scripted unsupported proposals were rejected **10/10**, but Rules supported recall was **0/9** and guarded V2 **2/9** on a provisional set. [Integration](../evals/reports/multimodal_dev_v1.md), [semantic comparison](branch-reports/m5-r3b6-semantic-heldout.md). | Resolving an evidence ID is necessary, not sufficient. Fail-closed abstention limits unsupported output but can suppress useful claims; accepted findings and false rejections need independent review. |
| Bounded checkpoints and local-first delivery | The scripted suite handled **3/3** controlled faults; R7 persisted one timeout and stopped under predefined rules. [Scripted report](../evals/reports/multimodal_dev_v1.md), [R7](../evals/reports/real_multimodal_r7_final_partial.md). | Explicit budgets and checkpoints make failure inspectable; an ambiguous in-flight operation is not replayed automatically, and exactly-once execution is not promised. A modular monolith and temporary cloud task keep the baseline inexpensive, but do not solve distributed durability. [Architecture ADR](adr/0001-modular-monolith-local-first.md). |

## What this evidence does—and does not—demonstrate

It demonstrates reproducible component measurements, typed and traceable
software integration under scripted decisions, bounded failure handling,
a lightweight Mock API demo, and a temporary operator-reported cloud delivery
path. It also exposes a material gap: the partial real-generative campaign
produced no functional investigation outcome. No independent human-validated
end-to-end benchmark, trusted VLM observation path, real video investigation,
live Bedrock inference, production deployment, or generalizable industrial
root-cause performance has been established. Fictional factory records and
MVTec images are **not linked operational data**. This boundary is part of the
portfolio evidence, not a claim that the engineering work is finished.
