# M5-R6d structured analytics closure

## Scope and provenance

The dataset is entirely fictional. Three existing revision-2 manuals supply
machine identities and normal limits; MVTec images are not linked to these
records. The ignored local operational dataset has eight CSV tables: 3 lines,
3 machines, 36 batches, 9,000 readings, 36 inspections, 3 maintenance events,
3 incidents and 3 document references. Seed 42 and UTC reference time
2026-02-01 are fixed. Manifest SHA-256:
`76f0e90fb98bbff157fcf13ae19d4d2148f63d99a96d4f14fb13cc1adcff7ae5`.
All eight table hashes were verified unchanged during evaluation.

## Implementation and audit

The generator refuses overwrite; validation checks typed rows, IDs, foreign
keys, time ordering, units, numeric ranges and document hashes. Document paths
are now restricted to exact known manual paths, closing a path-traversal
possibility in tampered CSV metadata. The analytics engine ingests validated
tables atomically into in-memory SQLite with primary/foreign-key constraints,
indexes, query-only mode and a deny-by-default authorizer. Public tool inputs
accept typed allowlisted operations, not SQL, paths or executable expressions.
Results are bounded, carry record-ID digests and dataset identity, and do not
claim causality. No reference answer or MVTec label enters the runtime dataset.
The default mission registry and public API remain unchanged.

## Measured offline evaluation

Run `uv run python evals/run_structured_analytics.py` after preparing the local
dataset. The versioned 25-case specification pins its manifest. Reference
calculations read original CSVs directly with standard-library functions;
they do not call the analytics service. The actual calls use an isolated
`ToolRegistry` with both native tools. The machine-readable report is
[structured_analytics_v1_report.json](../../evals/reports/structured_analytics_v1_report.json).

| Metric | Result | Denominator |
|---|---:|---:|
| Overall case pass | 25/25 | 25 cases |
| Numerical correctness | 14/14 | 14 analytical responses |
| Record/group selection | 19/19 | 5 record + 14 analytical responses |
| Provenance correctness/completeness | 19/19 | 19 successful responses |
| Expected invalid-input rejection | 6/6 | 6 rejection cases |
| Missing/empty handling | 3/3 | 3 targeted cases |

Numerical tolerance: `abs_tol=1e-10`, `rel_tol=1e-10`. Warm tool-call latency
for all 25 cases, including rejections: P50 13.0196 ms; nearest-rank P95
47.3899 ms. These are one local run, not cross-machine performance claims.
All expected rejections returned failure, not fabricated analytical values.

## Reproducibility and remaining boundary

The default CI profile uses locked core/dev dependencies; R6d adds none.
Offline tests create tiny fictional manual fixtures, so they do not depend on
ignored local PDFs, network, MVTec assets or model weights. The ignored
operational data and private manifests are never publication inputs.
Full offline suite: 688 collected, 685 passed, 3 skipped. Repository-wide
Ruff lint and `mypy src` passed. Scoped formatting of all R6d Python files
passed. The local checkout-wide Ruff format check reports 41 historical
CRLF-only files outside this change (despite the repository's LF attribute);
they were not rewritten. Git whitespace check passed. A Linux CI run is still
needed before claiming its full formatting gate passed. Publication preflight
also checked an LF-normalized temporary copy of all 165 tracked/intended Python
sources with Ruff: all 165 passed, and the temporary copy was removed.

R6c Video Understanding stays deferred: there is no actual video dataset or
validated temporal use case. R6e must separately decide how analytics tool
results become trusted mission evidence; this evaluation does not establish
agent success, causal accuracy or real-factory generalization. Sampled
inspection rates must never be reported as population batch reject rates.

## Intended publication inventory

`TASKS.md`, `README.md`, `docs/data_card.md`,
`docs/architecture/structured-factory-dataset.md`, this branch report,
`src/deepinvestigator/datasets/factory.py`,
`src/deepinvestigator/datasets/analytics.py`,
`src/deepinvestigator/tools/structured_analytics.py`,
`scripts/generate_factory.py`, `scripts/validate_factory.py`,
`tests/unit/test_factory_dataset.py`, `tests/unit/test_factory_analytics.py`,
`tests/unit/test_structured_analytics_tools.py`,
`evals/datasets/structured_analytics_v1.json`,
`evals/run_structured_analytics.py`, and
`evals/reports/structured_analytics_v1_report.json`.

Do not include local `data/synthetic/`, `data/corpus/`, private manifests,
untracked workspace configuration, unrelated modified modules or any
credentials. This inventory is the only intended R6d commit content; no push
or pull request is part of publication preparation.
