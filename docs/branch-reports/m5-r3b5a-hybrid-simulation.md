# M5-R3b.5a — predeclared offline hybrid simulation

## Decision policy v1 (fixed before replay)

`S` = supported, `C` = contradicted, `I` = insufficient_evidence. A definitive
verdict is S or C. The tables below are exhaustive by predicate priority;
predicates use only saved backend verdicts. IDs, labels, categories and rationales
are never decision inputs.

| Policy | Calls and decision, in priority order |
|---|---|
| H1 NLI consensus | Call MiniLM and DeBERTa. Equal verdicts (including I) → shared verdict; otherwise I. |
| H2 NLI cascade | Call MiniLM. S/C → MiniLM verdict; I → call DeBERTa and return its verdict. |
| H3 Conservative cascade | Call MiniLM. I → I, without escalation. S/C → call DeBERTa; equal definitive verdicts → shared verdict; otherwise I. |
| H4 Neural consensus | Call all three. All equal (including I) → shared verdict; otherwise I. |
| H5 LLM fallback | Call both NLI models. Equal S/C → shared verdict; both I → call Ollama and return its verdict; all other pairs → I. |
| H6 Majority voting | Call all three. A verdict with at least two votes (including I) → that verdict; three different votes → I. |

For every policy, a called backend's `error` or `unavailable` stops evaluation
immediately with that **operational status**, null semantic verdict, and no
subsequent calls. An uncalled backend's failure is irrelevant. No failure is
converted into I or bypassed by fallback. Calls are evaluated sequentially in
the order stated. One saved per-case latency is charged per simulated call;
these sums estimate warm sequential replay cost only, not hybrid runtime.

## Input integrity and scope

All four saved `mission_workflow.json` reports were present and validated against
the committed 36-case `semantic-grounding-dev-v1` dataset (SHA-256
`db4e692318ff6098927630b22f76a38369a8e7010fc9cd5badcd5ad6c6cafea1`).
Each has the development protocol, backend identity, recorded verifier/runner
source fingerprints and configuration, 36 unique aligned case IDs, matching
reference labels/categories, valid semantic/operational statuses and per-case
latencies. All 144 saved backend attempts completed, without operational errors.
Input report SHA-256, respectively Rules/MiniLM/DeBERTa/Ollama:
`1d5f3c2f11a108b0570de85647cbb83900bdcc101f7adc7a8c99cfe3719dbe55`,
`4f2b28a775a0d15982ff814fe248957fe7fe37b9acaf0703fa4f29cecc3a17fe`,
`8a98d3e9fdf9b6ce2239da1cf7dd903b013535227bd81288751e4cc409bd0465`,
`73c5b92c711fe992e2357526046fa705bc3474488cff689c1eff5df15f6ab3ee`.
The Ollama report's original `ollama_runtime.py` fingerprint predates the
documented Linux CI portability-only fix. The historical fingerprint was not
rewritten or compared to the changed source file. Saved configurations are
embedded in the replay output. No model was loaded or called.

The complete ignored output is
`data/processed/m5-r3b5a-hybrid-simulation-02/semantic_hybrid.json` (SHA-256
`57b51abf3336583ebe9c1664d17859e9562c0acede4a63c30ed0f80d0ea7489e`).
It records per-case verdict/status, backend calls, replay latency, improvements,
regressions, policy version, configuration, dataset and input hashes. The CLI
requires an explicit fresh child directory of ignored `data/processed` and
refuses overwrites. An earlier ignored `-01` exploratory replay was superseded
by `-02` after adding the dataset hash to output metadata; no input report
changed and no old output was overwritten.

## Development comparison

All rates below use all 36 attempts unless stated; unsafe acceptance uses the
24 non-supported references. `A P/R/rate` means abstention precision, recall,
and proportion of attempts. All policies have 36/36 operational coverage and
**0 errors / 0 unavailable**. The first four rows are saved standalones, not
reruns. Accuracy is correct verdicts / 36.

| Policy | Macro-F1 | Accuracy | Unsafe | Supported recall | Contradiction recall | A P/R/rate | Calls R/M/D/O | Escalated | Warm replay total / p50 / p95 |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|
| Rules | .1667 | 12/36 | 0/24 | 0/12 | 0/12 | 12/36; 12/12; 36/36 | 36/0/0/0 | 0/36 | 0.002 / ~0 / 0.1 s |
| MiniLM | .7529 | 27/36 | 1/24 | 8/12 | 9/12 | 10/16; 10/12; 16/36 | 0/36/0/0 | 0/36 | 1.773 / .043 / .098 s |
| DeBERTa | .7478 | 27/36 | 1/24 | 8/12 | 11/12 | 8/12; 8/12; 12/36 | 0/0/36/0 | 0/36 | 6.720 / .171 / .344 s |
| Ollama | .5981 | 22/36 | 6/24 | 11/12 | 5/12 | 6/13; 6/12; 13/36 | 0/0/0/36 | 0/36 | 331.594 / 9.112 / 13.701 s |
| H1 | .7505 | 27/36 | 1/24 | 7/12 | 9/12 | 11/18; 11/12; 18/36 | 0/36/36/0 | 36/36 | 8.493 / .212 / .427 s |
| H2 | .7468 | 27/36 | 1/24 | 9/12 | 11/12 | 7/10; 7/12; 10/36 | 0/36/16/0 | 16/36 | 5.157 / .051 / .427 s |
| H3 | .7505 | 27/36 | 1/24 | 7/12 | 9/12 | 11/18; 11/12; 18/36 | 0/36/20/0 | 20/36 | 5.108 / .193 / .243 s |
| H4 | .6103 | 22/36 | 1/24 | 6/12 | 5/12 | 11/24; 11/12; 24/36 | 0/36/36/36 | 36/36 | 340.087 / 9.335 / 14.127 s |
| H5 | .6649 | 24/36 | 6/24 | 9/12 | 9/12 | 6/10; 6/12; 10/36 | 0/36/36/10 | 36/36 | 106.496 / .215 / 14.127 s |
| H6 | .8074 | 29/36 | 1/24 | 9/12 | 9/12 | 11/16; 11/12; 16/36 | 0/36/36/36 | 36/36 | 340.087 / 9.335 / 14.127 s |

Confusion matrices below use rows **reference S,C,I** and columns **predicted
S,C,I**. Operational failures are excluded from these matrices, but none occurred.

| Policy | S row | C row | I row |
|---|---|---|---|
| Rules | 0,0,12 | 0,0,12 | 0,0,12 |
| MiniLM | 8,1,3 | 0,9,3 | 1,1,10 |
| DeBERTa | 8,1,3 | 0,11,1 | 1,3,8 |
| Ollama | 11,0,1 | 1,5,6 | 5,1,6 |
| H1 | 7,1,4 | 0,9,3 | 1,0,11 |
| H2 | 9,1,2 | 0,11,1 | 1,4,7 |
| H3 | 7,1,4 | 0,9,3 | 1,0,11 |
| H4 | 6,0,6 | 0,5,7 | 1,0,11 |
| H5 | 9,1,2 | 1,9,2 | 5,1,6 |
| H6 | 9,1,2 | 0,9,3 | 1,0,11 |

Relative to MiniLM, H1/H3 correct `sg_026` but regress `sg_006`;
H2 corrects `sg_010, sg_013, sg_016` but regresses `sg_030, sg_031, sg_032`;
H4 corrects `sg_026` but regresses `sg_006, sg_009, sg_014, sg_015,
sg_017, sg_021`; H5 corrects `sg_007, sg_008, sg_026` but regresses
`sg_006, sg_027, sg_028, sg_033, sg_034, sg_035`; H6 corrects
`sg_010, sg_026` with no case-level regression in this sample. All three
neural models and **all six hybrids** return supported on `sg_036`, whose
reference is insufficient. Model consensus therefore repeats, rather than
removes, the shared instruction-like-evidence error. H5 additionally inherits
five Ollama unsafe acceptances from its both-abstain fallback cases.

## Selection and limitations

On the narrow dimensions of unsafe count, accuracy, macro-F1 and warm replay
cost, the Pareto-efficient options are Rules (zero observed unsafe acceptance,
no useful acceptance), MiniLM (27/36 at ~1.8 s total) and H6 (29/36 at ~340 s).
Adding class-specific recall changes the frontier: H2 improves supported and
contradiction recall but loses abstention recall and makes four false
contradictions on insufficient references. H1/H3 add cost without net accuracy
or safety benefit; H4 sacrifices coverage; H5 raises unsafe acceptance.

**Recommendation: retain MiniLM as the experimental neural baseline for the
next, separately specified study; do not implement a hybrid yet.** H6's two
development corrections do not justify calling the much slower Ollama on all
36 cases while preserving the same unsafe failure. This does not promote
MiniLM: **Rules remain the default verifier**. A separate evidence-safety
experiment should target instruction-like passages and shared NLI/LLM errors;
no injection filter was implemented here.

Latency is a **replay-based warm sequential estimate** from individually saved
case times, not measured hybrid runtime. It excludes cold starts, model
co-residency effects and hybrid orchestration overhead; each standalone came
from a different run. MiniLM and DeBERTa recorded separate cold starts of
17.81 and 8.40 s; Ollama's separate cold warmup was 25.65 s. The 36 synthetic
development cases are small and not independently human-reviewed. No held-out
cases were opened or evaluated; no independent validation or production
readiness is claimed.

## Focused validation and frozen-artifact integrity

The focused offline policy suite passed 38 tests, including all 27 verdict
triples, operational failures, alignment and provenance rejection, label
independence, call accounting and overwrite protection. Changed-file Ruff lint
and format checks, mypy on the simulator, and Git diff checks passed. Git
reported no tracked changes to frozen held-out datasets, their review report,
or the historical Rules/MiniLM/DeBERTa/Ollama branch reports; held-out cases
were not opened. No full test suite, inference, dependency change or AWS action
was performed.
