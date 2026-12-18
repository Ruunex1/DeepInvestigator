# PR 29 publication manifest

## Exact intended commit scope

35 explicit paths; all other worktree changes are excluded.

- [README.md](../../README.md)
- [TASKS.md](../../TASKS.md)
- [src/deepinvestigator/api/app.py](../../src/deepinvestigator/api/app.py)
- [src/deepinvestigator/datasets/analytics.py](../../src/deepinvestigator/datasets/analytics.py)
- [src/deepinvestigator/domain/models.py](../../src/deepinvestigator/domain/models.py)
- [src/deepinvestigator/domain/claims.py](../../src/deepinvestigator/domain/claims.py)
- [src/deepinvestigator/domain/provenance.py](../../src/deepinvestigator/domain/provenance.py)
- [src/deepinvestigator/services/missions.py](../../src/deepinvestigator/services/missions.py)
- [src/deepinvestigator/services/config.py](../../src/deepinvestigator/services/config.py)
- [src/deepinvestigator/services/evidence.py](../../src/deepinvestigator/services/evidence.py)
- [src/deepinvestigator/services/claim_verification.py](../../src/deepinvestigator/services/claim_verification.py)
- [src/deepinvestigator/tools/registry.py](../../src/deepinvestigator/tools/registry.py)
- [src/deepinvestigator/tools/patchcore.py](../../src/deepinvestigator/tools/patchcore.py)
- [src/deepinvestigator/vision/service.py](../../src/deepinvestigator/vision/service.py)
- [src/deepinvestigator/evaluation/multimodal.py](../../src/deepinvestigator/evaluation/multimodal.py)
- [scripts/run_multimodal_evaluation.py](../../scripts/run_multimodal_evaluation.py)
- [scripts/validate_multimodal_analytics.py](../../scripts/validate_multimodal_analytics.py)
- [tests/unit/conftest.py](../../tests/unit/conftest.py)
- [tests/unit/test_claim_verification.py](../../tests/unit/test_claim_verification.py)
- [tests/unit/test_iterative_missions.py](../../tests/unit/test_iterative_missions.py)
- [tests/unit/test_multimodal_evaluation.py](../../tests/unit/test_multimodal_evaluation.py)
- [tests/unit/test_multimodal_evidence.py](../../tests/unit/test_multimodal_evidence.py)
- [tests/unit/test_multimodal_missions.py](../../tests/unit/test_multimodal_missions.py)
- [docs/architecture/iterative-mission-workflow.md](../../docs/architecture/iterative-mission-workflow.md)
- [docs/architecture/modality-verification.md](../../docs/architecture/modality-verification.md)
- [docs/architecture/multimodal-evidence.md](../../docs/architecture/multimodal-evidence.md)
- [docs/architecture/multimodal-mission-composition.md](../../docs/architecture/multimodal-mission-composition.md)
- [docs/branch-reports/m5-r6e-multimodal-closure.md](../../docs/branch-reports/m5-r6e-multimodal-closure.md)
- [docs/branch-reports/m5-r6e-publication.md](../../docs/branch-reports/m5-r6e-publication.md)
- [evals/datasets/multimodal_dev_v1.json](../../evals/datasets/multimodal_dev_v1.json)
- [evals/reports/multimodal_dev_v1.md](../../evals/reports/multimodal_dev_v1.md)
- [evals/reports/multimodal_dev_v1_final_a.json](../../evals/reports/multimodal_dev_v1_final_a.json)
- [evals/reports/multimodal_dev_v1_final_b.json](../../evals/reports/multimodal_dev_v1_final_b.json)
- [evals/reports/multimodal_dev_v1_patchcore_smoke.json](../../evals/reports/multimodal_dev_v1_patchcore_smoke.json)
- [evals/reports/multimodal_dev_v1_sources.json](../../evals/reports/multimodal_dev_v1_sources.json)

## Publication audit

Base revision: 8e66c06a90e019077ef8e78e4412cf8a6a9c8e36. Branch: feat/m5-r6e-multimodal-integration.

The source/runtime manifest remains the original evaluated pre-publication snapshot. All 19 documented source hashes are checked against the Git index after CRLF-to-LF normalization, including unchanged baseline sources/dependencies. No fingerprint is regenerated to conceal a code difference. Intended staged Python content is checked with Ruff using the repository configuration in a temporary LF-normalized copy; unrelated worktree files are not normalized.

Only the public versioned reference dataset and sanitized evaluation outputs are included. No raw operational rows, images, private asset catalogs, model weights, feature banks, checkpoints, credentials or local configuration are included. Public reports were scanned for private paths and credential patterns and reviewed against recorded claims. Private artifact identities appear only as hashes in the separate authorized smoke report.

Scripted integration, exact fixture document verification, real temporary-fixture analytics, simulated detector outputs and the separate single approved real PatchCore CPU smoke are distinguished explicitly. No real generative LLM evaluation, autonomous reasoning success or independent held-out performance is claimed.

Reuse validated results: 782 tests passed, 3 skipped; lint, mypy, scoped formatting and whitespace passed. The full suite and inference are not rerun for publication. Historical frozen reports, dependency files and CI definitions remain unchanged. Two final scripted reports still match after removing timing only.

Unrelated tracked changes remain excluded: datasets/__init__, datasets/manifest, llm/__init__, retrieval/__init__, retrieval/metrics. AGENTS.md, DATASET_SPEC.md and .vscode remain untracked and excluded. Their bytes are checked against a pre-staging snapshot.

This preparation authorizes one local commit only. No push or pull request is performed.

## Proposed PR

Title: feat: integrate evidence-grounded multimodal investigation workflow

- Add opt-in bounded iterative execution, native analytics/PatchCore tools and typed evidence.
- Verify numerical and visual claims deterministically and generate grounded reports; retain legacy defaults.
- Publish a reproducible 20-mission scripted development evaluation, separate real smoke and explicit limitations.
- Validation: 782 passed, 3 skipped; 20/20 expected outcomes; no unsafe acceptances among 10 unsupported proposals.

R7 retains real generative evaluation, independent annotation and detector generalization.
