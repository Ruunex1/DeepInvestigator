# Multimodal development integration evaluation v1

Scripted development reference suite, **not an independent held-out benchmark or LLM reasoning evaluation**.

20 reference missions: 7 ordinary successful, 10 expected abstentions, 3 fault/recovery cases. Expected counts and statuses were recorded in the versioned dataset before evaluation.

| Metric | Numerator / denominator | Rate |
|---|---:|---:|
| expected_workflow_outcome | 20/20 | 100.0% |
| tool_selection | 20/20 | 100.0% |
| tool_execution | 20/20 | 100.0% |
| native_execution_once | 20/20 | 100.0% |
| provenance | 24/24 | 100.0% |
| evidence_propagation | 24/24 | 100.0% |
| accepted_citation_validity | 10/10 | 100.0% |
| dependent_rounds | 1/1 | 100.0% |
| checkpoint_no_duplicates | 1/1 | 100.0% |
| controlled_failures | 3/3 | 100.0% |
| technical_completion | 19/20 | 95.0% |
| candidate_citation_resolution | 19/20 | 95.0% |
| candidate_citation_coverage | 20/20 | 100.0% |
| supported_preservation | 10/10 | 100.0% |
| unsupported_rejection | 10/10 | 100.0% |
| unsafe_acceptance | 0/10 | 0.0% |
| expected_abstention | 10/10 | 100.0% |
| analytics_verification | 11/11 | 100.0% |
| visual_anomaly_verification | 6/6 | 100.0% |

Technical completion intentionally excludes the budget-exhausted mission; expected outcome includes its correct partial result. Strata: success 7/7 completed and expected; abstention 10/10 completed and expected; fault/recovery 2/3 completed, 3/3 expected.

## Definitions and oracle

Tool selection checks the prescribed native sequence; execution checks charged attempts and separately instrumented real backend invocation counts. Native-once uses missions, including expected zero backend executions after validation/budget rejection. Provenance/propagation denominators are evidence observations (24); accepted citation validity counts citation references (10). Candidate resolution counts proposals whose complete citation set resolves; coverage counts proposals with any citation, including fabricated IDs. Supported preservation counts the 10 reference-supported findings; rejection/unsafe acceptance use the 10 unsupported proposals. Abstention correctness uses the 10 expected-abstention missions. Numerical verification uses 11 missions proposing typed analytics; visual uses six missions proposing typed visual or unsupported visual-only interpretations. Mixed association rejection is scored separately in the mission and unsafe metrics. Checkpoint/dependency denominators are one each; fault handling uses three missions. Undefined ratios produce null, not perfect scores.

The oracle reads fixture CSVs with csv.DictReader, computes counts and sample rates independently, and checks source-record SHA256/count/prefix plus manifest digest. It does not call FactoryAnalytics or claim verification to obtain reference arithmetic. Document extraction uses a real generated PDF and native retrieval. The document verifier is an exact fixture-text double, not an NLI model. Accepted structured snapshots must equal recorded evidence and cannot retain injected causal prose. Candidates are captured before verification and accepted findings afterward in the sanitized JSON outputs.

## Reproduction

```powershell
uv run python scripts/run_multimodal_evaluation.py --output evals/reports/multimodal-local-a.json
uv run python scripts/run_multimodal_evaluation.py --output evals/reports/multimodal-local-b.json
```

Outputs are exclusive-create; existing historical or new reports cannot be overwritten by the runner. Run from repository root. Temporary fixture generation uses seed 42, 120 readings/machine and generated PDF manual bytes. No operational dataset is regenerated. Provider receives only a script key, objective and returned results, not evaluator references. The runner patches native detector loaders/prediction only; real API composition, MissionService, registry, collectors and verification are exercised.

Published runs: [A](multimodal_dev_v1_final_a.json), [B](multimodal_dev_v1_final_b.json). Canonical results match exactly after removing only per-case latency and aggregate latency; no volatile mission IDs/checkpoints are published.

Run A nearest-rank p50/p95: 0.080777/0.115890 seconds. Run B: 0.080124/0.121129 seconds. Timing covers PDF ingestion + mission (including recovery), excluding fixture creation/application initialization; it is local integration timing, not inference/service capacity performance.

## Separate real PatchCore smoke

[Sanitized smoke](multimodal_dev_v1_patchcore_smoke.json): existing R6a pinned ResNet-18 weights matched the recorded full SHA256. Bottle/cable/metal_nut NPZ metadata had matching categories, fit/configuration identities and persisted calibration. Existing private catalog validated. Bottle bank loaded through the unchanged native loader. Exactly one approved bottle image was inspected on CPU through inspect_image; score 1.198919415473938, threshold 1.7060140371322632, normal. The typed finding was supported and retained score, threshold, decision and provenance. No downloads, training, calibration, bank writes or extra inspections. Only bottle loader/inference compatibility was exercised; the other two banks were metadata-inventoried, not loaded/inferred. No raw image, private path or catalog is published.

## Limits

This validates software integration and real fixture analytics, mostly simulated visual outputs, plus one distinct real PatchCore smoke. It does not demonstrate autonomous reasoning, detection quality/generalization, diagnoses, causal inference or legitimate links between MVTec and synthetic factory records. Record-page claims and mixed relationships remain unsupported. Generative model evaluation and independent annotation are R7. No frozen historical report was rewritten.

## Quality audit

Full offline suite: **782 passed, 3 skipped**, three warnings, 161.19 seconds.
Repository lint, mypy (85 source files), scoped formatting (21 Python files), Git
whitespace and historical frozen-artifact compatibility checks passed. Default CI
independence is tested by forbidding optional ML imports during actual evaluation.
[Source/runtime identities](multimodal_dev_v1_sources.json) accompany the results.
No staging, commits, pushes, cloud actions or historical report changes occurred.
