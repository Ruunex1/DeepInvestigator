# PDF-backed evaluation branch report

## Outcome

Added a separate PDF-backed retrieval benchmark without changing the synthetic
M5 dataset or its runner. The benchmark creates a fresh in-memory index over the
three local technical manuals for every run and validates it against a
content-free corpus manifest.

## Coverage

The 16 reference cases cover bottle, cable, and metal-nut production; machine
specific retrieval; cross-document questions; visual-evidence retrieval; and
safe abstention. It has eight development and eight held-out cases.

## Actual held-out results

- Evidence Recall@5: 7/8 (87.5%).
- Complete-evidence case rate: 6/8 (75.0%).
- Safe abstention: 0/1; the absent welding-voltage query returned unrelated
  chunks.

The failed metal-nut release query and abstention failure are intentionally
reported, not tuned away. No embedding model or LLM was added.

## Reproduce

Run `uv run python scripts/run_pdf_benchmark.py` with the three reviewed PDFs
under `data/corpus/`. The full configuration and output are in
`evals/datasets/pdf_corpus_v1.json` and
`evals/reports/pdf_manuals_v1_report.json`.
