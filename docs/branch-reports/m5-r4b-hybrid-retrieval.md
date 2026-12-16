# M5-R4b — BM25 and hybrid retrieval

## Implementation

The shared `RetrievalService` now supports `dense` (unchanged default), `sparse`
(BM25 Okapi), and `hybrid` (dense plus BM25). The API and mission search tool use
the same service. Sparse mode does not construct an embedding backend. PDF
chunking, evidence IDs, document provenance, and semantic verification are
unchanged. The index remains process-local and must be rebuilt after a restart
or mode/embedding change.

Technical tokenization case-folds but keeps hyphenated/underscored identifiers,
decimals, digits and units where contiguous. BM25 uses `k1=1.5`, `b=0.75`, and
non-negative IDF `log(1 + (N - df + 0.5)/(df + 0.5))`. Repeated query terms count
once; repeated document terms affect term frequency. Zero-match chunks are not
returned by the sparse branch. Hybrid fuses up to 20 candidates per branch (or
requested top-k, whichever is greater), equal weights, one-based ranks, and
`1/(60 + rank)` per branch. It deduplicates by evidence ID and breaks fused
ties by evidence ID. A failed dense backend raises an error, not an empty list.

`RetrievedPassage.score` is cosine similarity in dense mode, a positive BM25
score in sparse mode, and an RRF sum in hybrid mode. None is calibrated
confidence; scores must not be compared across modes or used alone to claim
safe abstention.

## Single PDF comparison

Command: `python scripts/compare_pdf_embeddings.py --output-dir
data/processed/m5-r4b-pdf-comparison --top-k 5` (the output directory must not
already exist). Source: `data/processed/m5-r4b-pdf-comparison/comparison.json`,
ignored by Git. Same three local PDFs, reviewed manifest, chunking, held-out
queries, judgments and top-k=5 as the prior PDF comparison. The MiniLM model is
the existing pinned revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`;
its artifact SHA-256 fingerprints and full configuration are in the JSON.
No new download or parameter tuning was performed.

| Configuration | Recall@5 | Complete evidence | Safe abstention | Indexing s | Warm query mean ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hashing dense | 7/8 (0.875) | 6/8 (0.750) | 0/1 | 0.135 | 1.684 |
| MiniLM dense | 8/8 (1.000) | 7/8 (0.875) | 0/1 | 1.885 | 19.345 |
| BM25 sparse | 8/8 (1.000) | 7/8 (0.875) | 0/1 | 0.137 | 0.526 |
| MiniLM + BM25 RRF | 8/8 (1.000) | 7/8 (0.875) | 0/1 | 1.842 | 23.534 |

The complete-evidence denominator includes one unanswerable case, so its
maximum here is 7/8. All four modes returned at least one result for that
unanswerable case; retrieval alone has no abstention policy. The timing is a
single local run, excludes model construction, and is not a robust latency
distribution. Hybrid did not improve Recall@5 over MiniLM on this small set.
This benchmark measures passage retrieval, not answer quality or diagnosis.

## Validation

Final focused retrieval, API, mission evidence/checkpoint, and PDF benchmark
tests: 64 passed. A BM25 score above 1 survived API, mission tool, evidence,
and checkpoint round-trip; NaN and infinity were rejected at passage and
evidence validation. Ruff lint, changed-file formatting, and mypy on `src`
passed. No full test suite, cloud operation, historical report rewrite, or new
dependency was involved.
