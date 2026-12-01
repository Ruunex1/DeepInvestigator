# M5 branch report: evaluation and reproducibility

## Outcome

Created a versioned 24-mission reference set and a deterministic baseline runner
on `feat/m5-evaluation`. The held-out report is reproducible locally without
network, credentials, or paid inference.

## Evidence

- [Mission dataset](../../evals/datasets/missions_v1.jsonl): 16 development and
  8 held-out missions spanning retrieval, ambiguity, missing evidence, failures,
  and prompt-injection resistance.
- [Machine-readable report](../../evals/reports/m5_baseline_report.json): exact
  configuration and metrics from the held-out run.
- [Human-readable report](../../evals/reports/m5_baseline_report.md): scoring
  denominators, actual results, and limitations.

## Important interpretation

The local retrieval baseline improves evidence-task success from 25.0% to 62.5%.
Citation verification removed one unsupported retained claim, but did not improve
retrieval success. These are synthetic corpus results, not a claim that the
system can diagnose real industrial failures.
