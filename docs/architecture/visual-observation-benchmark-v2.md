# Visual observation evaluation v2 — optional human semantics

Status: frozen before inference; no real benchmark executed.
This explicitly versions evaluator changes to [v1](visual-observation-benchmark-v1.md),
without tuning the VLM or changing outputs. The original v1 package/inventory and all
three pilot directories are preserved. No references were marked reviewed.

## Identities and invariants

[Versioned public inventory](../../evals/datasets/visual_observations_v2.json).
Private package: ignored `data/processed/vlm-benchmark-v2-auto/`.

| Identity | SHA256 |
|---|---|
| Ordered sample (unchanged) | f5176924b48e40331c6eb72d76a338d880ff518d94fca89b68deef5edbf9a9a9 |
| Model configuration (unchanged) | 786da3ee28d8b93bc2dbfe2408f2641fcc4d9800f10c439d055c23b3a7740f1b |
| Parent v1 freeze | 878811d17c6199a72c1e52fdd421b00836ef1eebe32932e3c5814f1d90ddc44c |
| Revised freeze, including evaluator sources | d1c68a64c20cb122bd8906b9e3b1cd3676e9424033249295d6d69d496db84285 |
| Lexical matching rules | 6f4c218282cdf86ff0ad8f02112abaefd2a79c8ec863d348c25527ff293c9225 |

Exactly the same 30 opaque assets, order and content hashes: five normal and five anomalous
per Bottle/Cable/Metal Nut. Same successful pinned SmolVLM2-500M checkpoint, prompt v2,
strict schema, generation settings, runtime identity and resource gates. Source hashes
now include the versioned label-matching implementation. No dependencies changed.
Reference text is not fabricated from labels/masks. Prior R6a dataset exposure and the
successful pilot's prompt-example copying limitation remain as documented in v1.

## Modes

- `run --automatic-only`: no human-reference prerequisite. The summary explicitly records
  `evaluation_mode=automatic_only` and `human_semantic_metrics=not_evaluated`. No supported
  claim, unsupported claim, semantic useful-coverage or abstention-appropriateness result
  is fabricated. Only official ground-truth agreement and operational metrics are computed.
- `run` without that flag: existing completed-reference gate and human-scoring template
  are preserved. Use the v2 review template, which is still blank. Post-inference `score`
  still requires actual completed judgments and validates hashes. Human scoring is optional,
  not replaced by a VLM judge or a claim that dataset labels are full visual descriptions.

The v1 source fingerprint intentionally fails after evaluator changes; use the v2 package
for either current mode. Old artifacts remain readable and unchanged.

## Automatic metrics retained

Appearance confusion TP/FP/TN/FN, balanced accuracy on determinate decisions with both
classes represented, decision coverage over all scheduled assets, accepted structured
output validity, operational coverage, indeterminate/abstention rates, exact normalized
duplicate observations, warm p50/p95, cold load, reported tokens and worker peak memory.
Definitions and zero-denominator null behavior remain those in v1. Appearance agreement
against benchmark anomaly labels is not human visual correctness. Failed/skipped scheduled
assets remain in coverage denominators. Raw outputs stay bounded, private and Git-ignored.

## Conservative object/defect agreement proxies

Exact rules are in [visual_label_matching.py](../../src/deepinvestigator/evaluation/visual_label_matching.py)
and the frozen private matching-rules.json. Only accepted descriptions and clear
observations are scanned; abstentions and uncertain observations are excluded. Text uses
Unicode NFKC/casefold, sentence/semicolon/newline clause boundaries and whole-word phrase
matching. Clauses containing listed negation/uncertainty markers (including no/not/free,
may/might/appears/seems) are excluded. This is deliberately incomplete, not semantic parsing.

- Object whitelist: bottle/bottles; cable/cables; metal nut(s)/hex nut(s).
  Generic round object, nut alone, spelling variants not explicitly listed, or multiple
  conflicting object categories yield no decision. Never select a candidate using truth.
- Defect matching requires exactly one predicted object category and exactly one listed
  positive defect type within that predicted category. Evaluate the predicted pair against
  the official category/type only afterward. Wrong object categories do not receive defect
  credit. Multiple positive defect types are uncovered rather than cherry-picked.
- Bottle: explicit large/small break/fracture/broken-area phrases, or contamination terms.
  Broken bottle alone cannot establish the dataset's large/small distinction.
- Cable: explicit bent wire, missing wire, cut inner/outer insulation, punctured insulation.
- Metal Nut: listed bent/deformed, discoloration, flipped/upside-down, scratch terms.
- No rules infer normal/good from silence, infer root causes, or inspect masks. Normal
  images are excluded from defect-type accuracy and separately checked for positive
  defect assertions. Official category, normal/anomalous and defect-type metadata remain
  exclusively evaluator-side; only RGB pixels and the fixed task enter the adapter.

Separate denominators are mandatory:

| Proxy | Denominator |
|---|---|
| Object coverage | uniquely matched objects / all scheduled images |
| Object agreement, matched | correct categories / uniquely matched objects |
| Object agreement, scheduled | correct categories / all scheduled images |
| Defect-type coverage | uniquely predicted defect pairs / scheduled anomalous images |
| Defect-type agreement, matched | correct category/type pairs / uniquely predicted pairs on anomalous images |
| Defect-type agreement, scheduled | correct pairs / all scheduled anomalous images |
| Normal positive-defect assertion rate | normal images with a uniquely predicted positive defect / scheduled normal images |

Counts and rule hashes accompany rates; undefined ratios are null. Missing text matches
mean uncovered, not semantically false. Lexical matches may still be visually wrong and
unmatched paraphrases may be correct. These proxies cannot establish natural-language
correctness, claim support, completeness or hallucination rates. Labels/masks are not
complete caption references. Do not publish these as human-level semantic scores.

## Windows CMD — subsequent automatic-only benchmark

```cmd
REM Run from the repository root.
".venv\Scripts\python.exe" scripts\run_visual_observation_benchmark.py run --package "data\processed\vlm-benchmark-v2-auto" --automatic-only --snapshot "data\processed\vlm\pinned-flat" --dataset-root "data\raw\mvtec_ad"
```

No annotation file is needed. A fresh UUID run directory is created. One persistent
worker, sequential inference, no concurrent CV/NLP model construction, no automatic retry
or fallback; existing worker failure/cleanup behavior and coverage accounting remain.

Validation: 130 affected offline tests passed, including automatic-only CLI execution
with a fake worker, the preserved human-reference gate, conservative matching/conflicts,
coverage/null denominators, label isolation and cleanup. Ruff, five changed-file format
checks, mypy (75 source files) and Git whitespace checks passed. Existing third-party
deprecation/line-ending notices remain. No real inference, installations or downloads.
