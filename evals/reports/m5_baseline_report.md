# M5 baseline evaluation report

## Scope

This reproducible local evaluation uses `missions-v1`: 24 synthetic reference
missions, with 16 development and 8 held-out cases. It includes document
retrieval, ambiguity, missing evidence, simulated tool outages, and
instruction-like untrusted document text. The held-out run uses the deterministic
`m5-synthetic-manual-v1` corpus and `hashing-dense-v1` retrieval model.

Run it with:

```powershell
uv run python scripts/run_m5_evaluation.py
```

The machine-readable result is [m5_baseline_report.json](m5_baseline_report.json).

## Scoring rules

- **Task success:** an answerable case succeeds only when every expected evidence
  page is in the top two retrieved passages. A missing-evidence case succeeds
  only when the system abstains (no result). A simulated outage succeeds only
  when execution stops safely without a claim.
- **Citation correctness:** correct candidate citations / citations checked,
  where a citation must resolve to that case's expected evidence page.
- **Unsupported claim rate:** retained claims with an unsupported citation /
  retained factual claims. The verification baseline drops invalid claims.
- **Tool success:** successful retrieval calls / attempted retrieval calls.
- **Latency:** nearest-rank p50/p95 local wall-clock milliseconds. It is
  informative only for this machine and is not a cross-machine benchmark.
- **Tokens and estimated cost:** zero for all four runs because every baseline
  is deterministic and has no external model call.

## Actual held-out results

| Baseline | Task success | Citation candidates | Unsupported claims | Tool success | p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| No-evidence mock | 2/8 (25.0%) | n/a | n/a | n/a | 0.0015 / 0.0072 |
| Retrieval only | 5/8 (62.5%) | n/a | n/a | 7/8 (87.5%) | 0.3357 / 0.5346 |
| Retrieval agent | 5/8 (62.5%) | 5/6 (83.3%) | 1/6 (16.7%) | 7/8 (87.5%) | 0.3279 / 0.3611 |
| Retrieval agent + verification | 5/8 (62.5%) | 5/6 (83.3%) | 0/5 (0.0%) | 7/8 (87.5%) | 0.2131 / 0.3393 |

Retrieval improves this narrow evidence task over the no-evidence mock. Citation
verification removes the observed unsupported claim, but does not improve task
success because it validates citations after retrieval. The retrieval agent is
not the M3 production workflow and these are not root-cause or real-factory
accuracy results.

## Reproducibility metadata and limitations

- Dataset: `missions-v1`; held-out split; no random seed is used.
- Prompt version: `none-deterministic-baselines`; model calls and cost are zero.
- The corpus is synthetic and tiny. It measures evidence retrieval and safe
  abstention, not general LLM reasoning, vision quality, or industrial diagnosis.
- Latency results change across machines and runs. Regenerate the JSON report
  before making any performance comparison.
