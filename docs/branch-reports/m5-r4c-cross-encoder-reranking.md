# M5-R4c ? Optional cross-encoder reranking

## Architecture and configuration

PDF validation ? content hashes and stable page/word-window evidence IDs ?
in-memory index ? dense, sparse, or hybrid candidates ? optional cross-encoder
? final top-k ? shared API and mission search tool ? unchanged evidence collection,
checkpointing and citation/semantic verification. No vector database migration.

Dense uses hashing by default or the existing pinned MiniLM sentence embedder.
Sparse uses BM25; hybrid uses equal-weight reciprocal-rank fusion (constant 60),
with 20 candidates per branch. Reranking requests max(20, top-k) first-stage
candidates by default, deduplicates evidence IDs preserving first occurrence,
scores pairs in batches of 16, and sorts descending with original-rank tie breaks.
Candidate depth is injectable on RetrievalService and never below requested top-k.
Empty candidates do not invoke the reranker. Failures are explicit (API 503 and
a failed mission tool result), never a silent fallback.

`DEEPINVESTIGATOR_RERANKER=none|minilm-ms-marco` is independent of
`DEEPINVESTIGATOR_RETRIEVAL_MODE=dense|sparse|hybrid` and
`DEEPINVESTIGATOR_EMBEDDING_BACKEND=hashing-dense-v1|minilm-l6-v2`.
The optional `DEEPINVESTIGATOR_RERANKER_SNAPSHOT` overrides the local directory,
not the accepted revision or fingerprints. Existing `semantic-nli` optional
CPU Torch/Transformers dependencies are reused; defaults import neither package.
Startup never downloads models. Historical evaluations do not select a reranker
unless explicitly injected; historical score and evidence semantics are retained.

## Model verification and safety

Official [model metadata](https://huggingface.co/api/models/cross-encoder/ms-marco-MiniLM-L-6-v2)
resolves the requested alias to `cross-encoder/ms-marco-MiniLM-L6-v2`.
Pinned revision: `233902d25c440f23af6f7d6e94d2946bac0bee0a`.
The [pinned model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/blob/233902d25c440f23af6f7d6e94d2946bac0bee0a/README.md)
declares Apache-2.0 and MS MARCO English passage-ranking training. Its examples
include negative scores and raw classification logits; configuration specifies
one label, identity activation, six BERT layers and 512 position embeddings.
Tokenizer metadata also specifies 512 tokens.

One explicit public snapshot download was made under ignored
`data/processed/model-cache/ms-marco-minilm-l6-v2/<revision>`.
Every downloaded artifact has a checked-in SHA-256 fingerprint in
`src/deepinvestigator/retrieval/cross_encoder.py` and in the comparison JSON.
Loading verifies these before importing optional dependencies, requires
safetensors, local-files-only and trust_remote_code=False. The cached loader
reuses the model across application instances in a process for the same path.
CPU-only Torch, float32, four threads, eval and inference_mode are enforced.
Shape must be (batch, 1); NaN/infinity fail. Pair tokenization uses longest-first
truncation to 512 tokens including special tokens; oversized pairs are counted
before truncation. Zero truncated pairs occurred in this run. Long future queries
or passages can lose relevant content; this is not full-document understanding.

Embedding models independently encode texts into reusable retrieval vectors.
The cross-encoder jointly reads query and passage, making candidate relevance
ranking more expensive. The NLI verifier instead evaluates claim/premise support;
relevance is not entailment. No NLI model or verifier implementation changed.
`RetrievedPassage.score` remains the original cosine/BM25/RRF score;
`reranker_score` is a separate optional raw logit (negative values allowed), not
calibrated confidence. Older payloads default this field to null. Mission tool
payloads preserve it through checkpoints while Evidence.retrieval_score retains
the original first-stage score. IDs, content, pages and sources are unchanged.

## Single final comparison

Command (run once):

```powershell
.venv/Scripts/python.exe scripts/compare_pdf_embeddings.py --output-dir data/processed/m5-r4c-final-comparison --top-k 5
```

Fresh ignored output: `data/processed/m5-r4c-final-comparison/comparison.json`.
Same three PDFs, reviewed manifest, 80-word chunks, held-out split and judgments.
No tuning, extra dataset, extra model comparison or historical overwrite.
MRR@5 averages reciprocal first relevant page rank over seven answerable cases;
Recall counts eight expected pages. Complete evidence includes all eight cases,
so the unanswerable case limits its maximum to 7/8. Abstention denominator is one.
Timing excludes model loading; warm query mean includes reranking, while rerank
mean measures its tokenization and inference portion. These are single-run local
means, not robust latency distributions. Full model identities, hashes and
configuration are recorded in the JSON.

| Configuration | Recall@5 | Complete | Abstention | MRR@5 | Index s | Warm ms | Rerank ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| hashing-dense-v1 | 0.875 | 6/8 | 0/1 | 0.690 | 0.106 | 2.32 | 0.00 |
| minilm-l6-v2 | 1.000 | 7/8 | 0/1 | 0.786 | 1.784 | 17.71 | 0.00 |
| bm25-okapi-v1 | 1.000 | 7/8 | 0/1 | 0.762 | 0.137 | 0.76 | 0.00 |
| minilm-bm25-rrf-v1 | 1.000 | 7/8 | 0/1 | 0.905 | 2.189 | 32.49 | 0.00 |
| minilm-bm25-cross-encoder | 1.000 | 7/8 | 0/1 | 0.762 | 2.327 | 934.83 | 909.34 |

Reranking did not improve coverage and worsened first-relevant-page ranking
relative to hybrid. BM25 remains the cheapest measured configuration with full
recall. The small repeatedly evaluated split cannot establish generalization;
MS MARCO relevance does not guarantee industrial-domain performance. All modes
return results for the unanswerable case: no abstention policy was introduced.
Reranker logits must not become an unvalidated abstention threshold.

## Validation and limitations

43 focused tests passed across reranking, retrieval, hybrid, PDF benchmark and
mission document search. Coverage includes injected scores, negative logits,
ties, duplicates, empty candidates, malformed scores, backend failure, API/tool
contracts, source preservation, checkpoint round-trip, missing snapshots and
optional dependency isolation. CI performs no neural downloads/inference.
Ruff lint, changed-file formatting, mypy src and Git diff whitespace checks passed.
An initial pytest temporary-directory permission error was resolved using a fresh
ignored repository-local basetemp; a dedup tie-order bug found by tests was fixed.
Existing Starlette/httpx deprecation warning remains. No full suite, AWS operation,
new mandatory dependency, staging, commit or push.

The index remains process-local; reranking cannot recover absent first-stage
candidates. Next step: review these measured quality/latency trade-offs before
choosing a deployment configuration; keep reranking opt-in.
Interview point: a relevance logit orders candidates; it neither proves a claim
nor provides a calibrated probability that evidence is sufficient.
