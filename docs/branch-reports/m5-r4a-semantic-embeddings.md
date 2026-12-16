# M5-R4a — Semantic retrieval embeddings

## Architecture and configuration

The existing process-local `RetrievalService` now accepts a typed batch encoder.
Hashing (256 dimensions, `hashing-dense-v1`) remains default. Opt-in MiniLM
produces 384-dimensional L2-normalized vectors, scored by dot product. The
same encoder is used for chunks and queries through document ingestion, the
search API and the mission `search_documents` tool. Chunking and evidence IDs
are unchanged. The index records encoder identity (including pinned revision
and weight hash) and rejects backend/dimension changes; switching requires
re-indexing. No persistent vector database migration was made.

Set `DEEPINVESTIGATOR_EMBEDDING_BACKEND=minilm-l6-v2` and optionally
`DEEPINVESTIGATOR_EMBEDDING_SNAPSHOT` as in `.env.example`. The existing
`semantic-nli` extra supplies CPU Torch and Transformers. The pinned model is
`sentence-transformers/all-MiniLM-L6-v2` at Hugging Face revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41` (Apache-2.0). The loader
checks SHA-256 for nine required files, including safetensors, and loads local
files only with remote code disabled. It uses float32 CPU inference, four
intra-op threads, attention-mask-aware mean pooling, and L2 normalization.
Model loading is cached once per process. The model's sentence-transformers
configuration caps input at 256 word pieces; truncation is counted, and longer
chunks/queries may lose relevant text. Model download is an explicit separate
step, never application startup. The weights are approximately 91 MB; Torch,
Transformers and their runtime memory add substantially more. No GPU is needed.

This embedding model ranks passages. It is **not** the existing NLI semantic
verifier, which assesses whether retrieved evidence supports a finding.

## One held-out PDF comparison

Command: `python scripts/compare_pdf_embeddings.py --output-dir
data/processed/m5-r4a-pdf-comparison-20261216 --split heldout --top-k 5`.
The output is ignored and fresh, at
`data/processed/m5-r4a-pdf-comparison-20261216/comparison.json`. Both runs
used the same reviewed `pdf-manuals-v1` manifest: three local PDFs, 41 chunks,
eight held-out queries, identical 80-word chunking and top-5 ranking. The
revision and nine artifact fingerprints are recorded in the JSON report.

| Backend | Evidence recall@5 | Complete evidence / all cases | Safe abstention | Indexing | Warm mean case latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hashing | 7/8 (0.875) | 6/8 (0.750) | 0/1 | 0.192 s | 0.959 ms |
| MiniLM | 8/8 (1.000) | 7/8 (0.875) | 0/1 | 1.744 s | 20.710 ms |

Complete-evidence rate includes the one unanswerable case in its denominator,
but that case cannot count as complete under the existing metric definition.
Warm mean case latency includes search and benchmark scoring overhead; it is
not isolated model latency. MiniLM recorded zero truncated inputs in this run.
Neither backend abstained on the unanswerable query. Semantic similarity is
**not** calibrated confidence, and no score threshold was tuned or imported
from hashing. This small corpus does not establish generalization or answer
quality. No new dataset, reranker, hybrid search or verifier change was made.

Model metadata, pooling recipe and truncation limit were checked against the
[Hugging Face model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
and the [pinned revision](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41).

## Validation and limitations

Focused retrieval, API, mission-tool, PDF benchmark and observability tests:
44 passed. Ruff lint and changed-file formatting passed; mypy passed for all
58 source files; `git diff --check` passed. The first pytest invocation used
an inaccessible sandbox temp directory; rerunning with an ignored workspace
`--basetemp` passed. No full repository suite, AWS operation, paid call,
push or merge was performed.

The index remains in-memory, so API process restarts require re-ingestion.
This benchmark does not tune abstention or establish calibrated confidence.
Historical evaluations and the NLI verifier were not changed.
