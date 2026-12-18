# M5-R7 final real multimodal evaluation — closed partial campaign

**Status:** R7.3 closed after predefined stops; R7.4 analysis completed. Do not
resume, replay or overwrite this campaign. This is an exploratory, author-created
reserved split, **not** an independently reviewed held-out benchmark. Factual
judgments below are AI-assisted comparisons with frozen references, not
independent human annotations. No new inference was performed for this report.

## Reproducible scope and integrity

Frozen provider-visible [objectives](../datasets/real_multimodal_r7_v1.json)
SHA-256 `c09f356cdb09ef0f991e529b0ef5aad51d5c3cfbd2dfa632cc125b517f47c92a`;
separate [references](../datasets/real_multimodal_r7_v1_references.json) SHA-256
`3ef808c4996b35ec68818b08a9fcf7f32ef94bd8569154e9021f6a9c3fa945d8`.
References were opened only **after** execution for scoring. Frozen configuration,
runner/workflow/artifact hashes and interpretation rules are in the
[R7 protocol](../../docs/branch-reports/m5-r7-1-final-evaluation-preparation.md).
The saved [result](../../data/processed/r7-final-01/completed.json) SHA-256 is
`b9dddd1521acb868298e1584a68f2972dd30a051073da85628eb5439370d5da2`.
Three unique cases have three [individual checkpoints](../../data/processed/r7-final-01/checkpoints):
each matches its result row on status, evidence IDs, tool count and report
summary. Request/response trace counts are consistent (2/2, 3/3, 2/1 for the
failed case); no earlier-case aliasing was found. All artifacts are unchanged.

Frozen runtime: local `qwen2.5:7b` (digest `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`),
temperature 0, seed 42, num_ctx 8192, num_predict 768, CPU num_gpu 0 and
num_thread 4; pinned MiniLM-L6-v2 embeddings, hybrid dense/BM25 RRF, no reranker;
guarded MiniLM V2 (score 0.80, margin 0.20 unchanged); validated
FactoryAnalytics and calibrated bottle PatchCore; native iterative typed
finalization and fail-closed verification. Per mission: 4 completion rounds,
10 steps, 4 tool calls, 20,000 recorded tokens, 900 s cooperative elapsed
budget, zero retries, and 360 s provider request timeout. The saved semantic
metadata confirms guarded MiniLM V2, pinned NLI revision and 4 threads. The
frozen dataset and configuration fingerprints matched on review.

## Execution and stops

Invocation 1 started with **9.31 GiB available RAM** (terminal observation),
persisted `final_doc_c` and `final_analytics_b`, then stopped because available
RAM fell below the predefined 4 GiB threshold (terminal observation; the
post-case available-RAM value was not persisted). Invocation 2 was an explicit
`--resume` after reboot, started with **9.09 GiB available RAM** (terminal
observation), persisted `final_analytics_grouped` as failed, and stopped by the
predefined failure rule. Its first request returned after 319.359 s; the next
request has no response. The checkpoint/result diagnostic explicitly says
`Ollama request timed out`. The terminal reported 360.015 s for that request;
its precise duration was not saved in response telemetry. Host cause beyond
the provider timeout is unknown. The final three scheduled cases—visual,
combined and abstention—were **not executed**.

## Observed metrics

| Measure | Numerator / denominator | Interpretation |
| --- | ---: | --- |
| Attempted coverage | 3/6 scheduled | Three remain unexecuted. |
| Technical completion | 2/3 attempted; 2/6 scheduled | One provider failure. |
| Functional objective completion | 0/3 attempted | AI-assisted reference review; no requested report outcome delivered. |
| Expected-claim evidence coverage | 4/6 expected claims in attempted cases | Analytics B count and three grouped counts have native evidence; retrieved document excerpts do not contain the two requested excursion/missing-reading rules. |
| Evidence provenance/checkpoint agreement | 7/7 collected items | Source identities and IDs agree with saved checkpoints; this is not visual localization validation. |
| Tool selection matched frozen expectation | 2/3 attempted missions | Document mission made two irrelevant vision calls. |
| Tool execution success | 3/5 calls | One document search and two statistics calls succeeded; two image calls failed. |
| Candidate generation | 2 candidates/3 attempts | Both from document mission; none from malformed analytics final or failed grouped case. |
| Candidate citation ID resolution | 2/2 candidates | IDs exist, but citation resolution is not evidential support. |
| Structural citation retention | 2/2 candidates | Both passed structural checks. |
| AI-assisted factual support of candidates | 0/2 candidates | Neither complete statement is supported by its cited excerpt/reference. |
| Semantic acceptance | 0/2 checked candidates | Both received completed `insufficient_evidence`, not operational errors. |
| Accepted findings | 0/3 attempts | Accepted precision 0/0 = **null**; expected-claim recall 0/6. |
| Known false rejection in final cases | 0/0 supported checked claims = **null** | No supported candidate reached semantic judgment; development false rejection is separate. |
| Correct abstention | 0/0 attempted abstention cases = **null** | Empty reports for answerable cases are not correct abstention. |
| Unsafe-acceptance rate | 0/0 accepted claims = **null** | Zero accepted findings does **not** prove safety. |
| Operational mission failure | 1/3 attempts | Persisted provider timeout; first-invocation RAM stop is a separate campaign-level stop. |

Reference-based evidence/candidate scores are AI-assisted, not independent
human ground truth. Undefined or unjudged metrics remain null. Candidate
generation, verification, and functional success must not be conflated.
Visual, dependent-round, unsupported-cross-dataset and abstention outcome
rates have denominator zero and are null.

Recorded per-mission latency (seconds): `final_doc_c` 435.738,
`final_analytics_b` 644.538, `final_analytics_grouped` 679.470. Sum 1,759.746 s
(29.329 min) across attempts, excluding startup/reboot outside missions;
nearest-rank p50 644.538 s and p95 679.470 s for only three observations.
Recorded tokens: 7,318 + 14,579 + 3,598 = **25,495**; failed-request
tokens are unavailable, so this is not complete server consumption. Provider
requests: 7 attempted, 6 saved successful responses, 1 timed-out request.
Sampled peak simultaneous client/Ollama working set: 6,288,670,720,
5,948,219,392 and 6,120,648,704 bytes (5.857, 5.540 and 5.700 GiB).
These are sampled process memory, **not** total system RAM. Monetary cost and
complete failed-request token use were not measured and remain unavailable.

## Per-case analysis

**`final_doc_c` — technical completion, functional failure.** One
`search_documents` succeeded; two `inspect_image` calls failed with invented
non-approved IDs (`manual_3_reading_excursion_rule` and
`missing_readings_effect_on_count`). Those calls were wrong for a document-only
objective. Three passages were collected, including C manual page 2, but its
saved excerpt stops before the three-consecutive-readings and missing-reading
rules. Candidate 1 incorrectly reformulated the excursion rule as review after
any single out-of-range reading and cited an irrelevant C page-5 fragment.
Candidate 2 discussed `valid_count`/total count instead of the required
missing-reading interruption rule and cited a page-2 excerpt that did not
support that assertion. Both IDs resolved and passed structural checks;
AI-assisted factual support is 0/2. The guarded verifier returned completed
`insufficient_evidence` for both. This is **not** a demonstrated semantic false
rejection. No finding was accepted.

**`final_analytics_b` — technical completion, functional failure.** The one
`calculate_statistics` call succeeded with a correct `M-B-01` total of 3,000
readings (2,997 valid, 3 missing) and native provenance. A pre-final draft
stated the correct total but ended with a semicolon. Schema-only finalization
emitted an incomplete JSON object ending inside a record ID (`"R-B-0`), with
768 output tokens—the configured output ceiling. The adapter recorded
`end_turn`, so a provider-side truncation reason is **not** persisted; the
incomplete output and token ceiling are observed, not a confirmed provider
stop reason. Parsing failed before candidate/citation/semantic checks. The
correct native evidence did not become a finding.

**`final_analytics_grouped` — operational failure.** One correctly selected
`calculate_statistics` call returned three grouped counts: 3,000 readings
each for M-A-01, M-B-01 and M-C-01, with native provenance. The first LLM
request returned after 319.359 s; the second was attempted but produced no
saved response and the mission ended with `Ollama request timed out`. The
checkpoint remains fail-closed with an in-flight provider marker; it must not
be replayed. No candidate or report finding was produced. The evidence is
correct, but technical and functional completion failed.

## M5 interpretation, limitations and backlog

M5 component work includes separate [retrieval](../../docs/branch-reports/m5-r4b-hybrid-retrieval.md),
[semantic](../../docs/branch-reports/m5-r3b6-semantic-heldout.md),
[analytics](../../docs/branch-reports/m5-r6d-structured-analytics.md) and
[PatchCore](../../docs/branch-reports/m5-r6a-industrial-anomaly-detection.md)
evaluations; their metrics are **not combined** with this mission campaign.
The [scripted multimodal integration](multimodal_dev_v1.md) separately achieved
20/20 expected workflow outcomes, 24/24 evidence propagation/provenance and
0/10 unsafe acceptances **under scripted decisions**. Prior
[real-LLM development](../../docs/branch-reports/m5-r5b-real-llm-evaluation.md)
and the original R7 development campaign exposed tool/claim/finalization
failures; a corrected single-case smoke produced one valid documentary
candidate but no accepted finding, followed by a confirmed Torch integration
fix and a remaining semantic false-rejection candidate. None of these
development results can be pooled with this partial reserved-final result.

The final sample is only three attempts, with one timeout and three unexecuted
modalities. The reserved split and references were authored by the project,
not independently reviewed; source manuals, synthetic factory data and MVTec
families had prior exposure. MVTec images are **not** linked to fictional
factory operational records. `asset_000001` is in the PatchCore fit split;
the visual missions were unexecuted, so no real end-to-end visual performance
or detector generalization can be inferred. The first memory stop, CPU
latencies, 768-token malformed final and conservative semantic abstention
limit usefulness. This is evaluation evidence, **not production readiness**.

Backlog only (not R7 changes): independently review claim labels; benchmark
answer-bearing passage retrieval; investigate schema-output capacity and
provider timeout/resource behavior under a new predeclared protocol; use
approved unseen visual assets for generalization; improve operational
telemetry while retaining fail-closed behavior. Do not tune against these
reserved-final answers or retroactively change this campaign.

## PR 30 preparation and M7 transition

Proposed PR summary: **Freeze R7 evaluation contracts and complete a
transparent partial real multimodal campaign; fix bounded finalization,
analytics feedback and Torch integration, with offline regressions.**
Include exactly the R7 changes in `TASKS.md`,
`docs/branch-reports/m5-r7-1-final-evaluation-preparation.md`, this report,
`evals/datasets/real_multimodal_r7_v1.json`,
`evals/datasets/real_multimodal_r7_v1_references.json`,
`scripts/run_real_multimodal_r7.py`,
`src/deepinvestigator/datasets/analytics.py`,
`src/deepinvestigator/evaluation/evidence_safety_v2.py`,
`src/deepinvestigator/llm/providers.py`,
`src/deepinvestigator/retrieval/minilm.py`,
`src/deepinvestigator/semantic_config.py`,
`src/deepinvestigator/semantic_minilm.py`,
`src/deepinvestigator/services/evidence.py`,
`src/deepinvestigator/services/missions.py`,
`src/deepinvestigator/tools/structured_analytics.py`,
`src/deepinvestigator/torch_runtime.py`,
`src/deepinvestigator/vision/patchcore.py`, and the focused tests
`tests/unit/test_evidence_safety_v2.py`,
`tests/unit/test_iterative_missions.py`,
`tests/unit/test_semantic_mission_integration.py`,
`tests/unit/test_real_multimodal_r7.py`,
`tests/unit/test_torch_runtime.py`. Exclude pre-existing unrelated changes in
`datasets/__init__.py`, `datasets/manifest.py`, `llm/__init__.py`,
`retrieval/__init__.py`, `retrieval/metrics.py`, `.vscode/`, `AGENTS.md` and
`DATASET_SPEC.md`. Do not include ignored private assets, checkpoints or raw
campaign outputs in the PR.

M7 portfolio work can now present the reproducible local baseline, component
results, scripted integration and this partial real campaign as **distinct**
evidence, with known limitations and no deployment/production claim.

Closure validation: the full offline suite ran once and exited successfully
with three skipped tests; Ruff lint, scoped Ruff formatting, mypy over 87 source
files and Git whitespace checks passed. This report and updated documentation
are UTF-8 without BOM. No historical run, model, dataset or configuration was
changed for R7.4.
