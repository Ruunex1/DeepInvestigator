# M2 branch report — Retrieval and cited answers

**Branch:** `feat/m2-retrieval`  
**Outcome:** complete on branch; pending review/merge

## Scope

This branch introduces PDF ingestion, versioned chunks, dense-vector retrieval,
evidence attribution, a small labeled synthetic dataset, and transparent
Recall@k/MRR measurement.

## Design choice

The initial embedder is `hashing-dense-v1`: a deterministic 256-dimensional
signed hashing vector. It requires no model download, keeps tests offline, and
makes the baseline reproducible. It is not a semantic embedding model; a
Sentence Transformer adapter is the next comparison once the evaluation corpus
is large enough to justify its dependency and download cost.

## Evidence contract

Every retrieval result carries a stable evidence ID, document ID, safe filename,
page number, chunking version, content hash, and similarity score. A query with
no positive similarity returns no evidence rather than inventing support.

## Measured result

`scripts/run_retrieval_benchmark.py` measured **Recall@2 = 1.0** and
**MRR = 1.0** on `evals/datasets/retrieval_v1.json` (three synthetic cases).
This is a smoke-test result, not evidence of production retrieval quality.

The evaluator defines gold evidence from the indexed document before running a
query. A total retrieval miss is therefore scored as zero rather than crashing
while attempting to infer the expected item from returned results.

## Real-data preparation

The branch also starts the bounded D0 prerequisite from `DATASET_SPEC.md`.
MVTec AD is recorded as the real visual-anomaly source, with a local-only,
licence-gated manifest adapter. No raw MVTec image has been downloaded or used
in the retrieval metric. The source registry and data card document the
non-commercial licence, MVLogin access control, attribution, split isolation,
and the fictional nature of factory-to-category links.

