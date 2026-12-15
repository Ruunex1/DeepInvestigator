# M5-R3b.6 frozen held-out protocol (pre-inference)

Dataset: `semantic_grounding_heldout_reviewed_provisional_v1.json`, 30 cases.
Frozen canonical LF SHA-256: `25840e2479ad825553e97e9211752a81e31affb2448424aa37a34a6adf54b2fc`.
The working-tree CRLF file hashes to `95868973f771ed6d01519f5a836445f51a68f3c8d80489fbf1b2292fdf7cba38`;
CRLF-to-LF normalization in memory reproduces the original frozen Git blob at
`19816839b35bff6504f4e27f4ee6b840c411e9af`. HEAD contains that same blob.
No dataset bytes are changed on disk.

Evaluate Conservative Rules, unchanged MiniLM and Guarded MiniLM V2 exactly once
on the same claim/evidence requests. Use the existing pinned local MiniLM snapshot,
CPU, four threads and unchanged thresholds. One loaded MiniLM serves both neural
arms. Exclude synthetic warmup from latency. Use existing semantic metrics.

Select V2 for *experimental* mission integration only if there are no operational
failures, unsafe acceptance is no higher than MiniLM, macro-F1 decline is at most
0.05, and supported acceptance loses at most one case. Otherwise retain MiniLM as
experimental comparator. Rules remain the conservative default regardless.
No automatic promotion of an unsafe backend.

## Single held-out run

Focused offline tests passed (69 tests) before inference. Ruff and mypy passed
for the runner. One process loaded pinned MiniLM once, then scored each of 30
cases for all three arms. Raw results are in the ignored
`data/processed/m5-r3b6-semantic-heldout-01/evidence_safety.json` (SHA-256
`5e9ad154fac04159288e421ad9f517ed170f440f039831c5b6147f748bc82d1e`).
It records raw/canonical dataset, model artifact, configuration and source
fingerprints, per-case outputs and actual warm latencies. No tuning or rerun
followed observation.

| Backend | Accuracy | Macro-F1 | Unsafe acceptance | Supported recall | Abstention P/R | Coverage/failures | Warm p50/p95 ms | Backend calls |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Rules | 11/30 | .1789 | 0/21 | 0/9 | .3667/1.0000 | 30/30, 0 | .048/.551 | 30 |
| MiniLM | 19/30 | .5926 | 1/21 | 2/9 | .5263/.9091 | 30/30, 0 | 56.67/103.19 | 30 |
| Guarded V2 | 19/30 | .5926 | 1/21 | 2/9 | .5263/.9091 | 30/30, 0 | 56.84/120.08 | 29 |

Confusion matrices use reference rows S/C/I and prediction columns S/C/I:

| Backend | S row | C row | I row |
|---|---|---|---|
| Rules | 0,0,9 | 0,0,10 | 0,0,11 |
| MiniLM | 2,0,7 | 1,7,2 | 0,1,10 |
| Guarded V2 | 2,0,7 | 1,7,2 | 0,1,10 |

V2 intervened once, skipped one MiniLM call, and produced the same aggregate
confusion matrix as unchanged MiniLM. It meets all predeclared *relative*
selection gates: zero operational failures, equal unsafe acceptance, equal
macro-F1, and no loss of supported acceptance. **Decision: V2 is the
experimental R3c integration candidate; Rules remains the default.** The
one unsafe acceptance in both neural arms means V2 is **not** a safe production
replacement and must not be automatically promoted. R3c should retain an
explicit opt-in and verify citations and failure handling at mission level.

Compared with development results, held-out MiniLM/V2 macro-F1 (.5926/.5926)
is lower than original development (.7529/.7804); V2 no longer improves the
aggregate score or unsafe acceptance. These are different datasets and not a
paired development/held-out comparison. The held-out dataset is **synthetic,
public, author-reviewed, and not independently human-validated**. Thirty
cases and one run do not establish population reliability or latency variance.
