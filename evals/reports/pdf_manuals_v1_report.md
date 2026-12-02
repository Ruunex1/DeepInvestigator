# PDF-backed manuals benchmark

## Purpose

This is separate from the synthetic M5 regression suite. It indexes the locally
provided technical PDFs in `data/corpus/` from scratch, validates them against
[pdf_corpus_v1.json](../datasets/pdf_corpus_v1.json), and evaluates the
PDF-specific reference set in
[pdf_manuals_v1.jsonl](../datasets/pdf_manuals_v1.jsonl).

The source PDFs remain local and untracked. The manifest records only filenames,
hashes, IDs, page counts, and chunk counts.

## Configuration

| Field | Value |
| --- | --- |
| Corpus | 3 PDFs; 15 pages; 41 chunks/vectors |
| Embedding | `hashing-dense-v1`, 256 dimensions |
| Chunking | `word-window-v1`, 80 words |
| Index lifecycle | Fresh in-memory index per run; no cache |
| Held-out cases | 8; top-k = 5 |

## Actual held-out result

| Metric | Result |
| --- | ---: |
| Expected evidence passages | 8 |
| Expected passages retrieved | 7 |
| Evidence Recall@5 | 87.5% |
| Cases with complete evidence | 6/8 (75.0%) |
| Safe-abstention successes | 0/1 (0.0%) |

The benchmark intentionally retains two failures:

- The metal-nut release-criteria case did not retrieve its expected page within
  the top five results.
- The absent welding-voltage question returned unrelated chunks, so the hashing
  baseline did not abstain safely.

These results measure retrieval evidence coverage only. They do not establish
answer correctness, root cause, model reasoning, or production performance.

## Run it

```powershell
uv run python scripts/run_pdf_benchmark.py
```

For a reviewed corpus update, regenerate the manifest explicitly, inspect its
hash changes, and then rerun the benchmark:

```powershell
uv run python scripts/run_pdf_benchmark.py --write-manifest
```
