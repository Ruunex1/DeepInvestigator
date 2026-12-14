# M5-R3b.1: deterministic semantic baseline

## Local inventory (point-in-time, not a deployment claim)

The machine reported an AMD Ryzen 7 5700U with 16 logical processors, about
16 GiB installed RAM, 15.35 GiB OS-visible RAM and 2.41 GiB available at the
time of inspection; drive C had approximately 74.7 GiB available. Windows
reported AMD Radeon integrated graphics and an `AdapterRAM` value of 512 MiB;
this field does not establish dedicated VRAM or total shared GPU memory. No
NVIDIA device or `nvidia-smi` was detected, and CUDA capability was not verified.
The project environment uses Python 3.12.16; PyTorch, Transformers,
sentence-transformers and ONNX Runtime were not installed there.

An Ollama executable and a local `llama3:instruct` manifest were found. The CLI
could not contact its daemon in this sandbox and attempted a blocked local log
write; model loadability and inference were not verified. No model was downloaded
or executed. Available memory and disk figures vary over time.

## Protocol and rule baseline

The runner sends only `VerificationRequest` claim and cited evidence to an
injected verifier; reference labels/rationales never enter that call. Returned
IDs and identity are checked. Timeouts become unavailable; exceptions and invalid
outputs become sanitized operational errors, separate from semantic insufficiency.
The runner catches `TimeoutError` raised by a backend; it does **not** impose a
hard execution timeout or interrupt a stuck call. Future NLI/LLM backends must
provide appropriate execution limits before use.
Cases execute in a deterministic hash-derived ID order rather than the dataset's
label-grouped order; this is not a secret ordering or a defense against a
malicious stateful backend. Actual elapsed times are recorded. The report records
the dataset, rule-source and runner-source SHA-256, version, configuration, per-case
predictions and all existing conditional/end-to-end metrics. The runner accepts
only the development dataset schema. A required fresh output directory under
ignored `data/processed` uses the existing non-overwrite/path-alias guard.

`conservative-rules-v1` is input-dependent, with no case IDs or reference lookup.
It accepts exact normalized single-sentence matches, aligned equal quantities with
limited pressure/voltage/volume conversions, explicit `is/was exactly` numerical
contradictions, and a narrow simple-state copular `not` inversion.
Different entities or quantity contexts do not align; unsupported expressions
abstain. Conflicting support and contradiction abstain. Negative values,
non-exact numeric bounds, causality/recommendation language, questions and
instruction-like sentences are conservatively excluded from those rules. The
verifier refuses unsupported operators, signs, inequalities, tolerances, ranges,
scientific notation, decimal commas, quotations and multi-sentence passages rather
than stripping them. Technical unit symbols preserve case. Modal/non-exclusive
quantities and complex negation scope abstain rather than assert contradiction.
The implementation does not combine partial support across passages, and exact
lexical matching is not a general semantic inference procedure. Scores are not
probabilities. The rule does not establish safety for arbitrary phrasing.

After the initial development run, general adversarial checks identified the
possibility of treating differing upper bounds or negated quantities as direct
contradictions, and later treating a question as an assertion. Those rules were
made more conservative, with tests. The final rerun and initial run both yielded
the same all-abstain verdict pattern. These were correctness changes, not
iterative tuning to increase the development score.

## Actual development result

The final local run in ignored `data/processed/m5-r3b1-dev-05/` used dataset
SHA-256 `db4e692318ff6098927630b22f76a38369a8e7010fc9cd5badcd5ad6c6cafea1`.
The reported verifier-source SHA-256 is
`be2a6d02045d4116b4631be69aca05e41a04ec0dcaf33fa8f953d550dae07ca2`;
runner SHA-256 is `4cbcedff33dccecf5f9c2353bddd649300eb8702c4081c5b64bea64454fef5bc`.
All 36 predictions were `insufficient_evidence`.
There were **zero case-level prediction changes** relative to dev-04. The change
was correctness hardening, not a held-out evaluation or score-optimization run.

| Reference \\ prediction | Supported | Contradicted | Insufficient |
| --- | ---: | ---: | ---: |
| Supported | 0 | 0 | 12 |
| Contradicted | 0 | 0 | 12 |
| Insufficient | 0 | 0 | 12 |

| Metric | Numerator / denominator | Value |
| --- | --- | ---: |
| Supported precision | 0/0 | unavailable |
| Supported recall / F1 | 0/12; 0/12 | 0; 0 |
| Contradicted precision | 0/0 | unavailable |
| Contradicted recall / F1 | 0/12; 0/12 | 0; 0 |
| Insufficient precision / recall / F1 | 12/36; 12/12; 24/48 | 0.333; 1; 0.5 |
| Macro-F1 | 0.5/3 | 0.167 |
| Semantic judgment coverage | 36/36 | 1 |
| End-to-end correct verdicts | 12/36 | 0.333 |
| Unsupported false acceptance, conditional / end-to-end | 0/24; 0/24 | 0; 0 |
| Supported false rejection / acceptance recall | 12/12; 0/12 | 1; 0 |
| Contradiction recall | 0/12 | 0 |
| Abstention precision / recall | 12/36; 12/12 | 0.333; 1 |
| Operational failures / errors / unavailable | 0/36; 0/36; 0/36 | 0 |

Measured per-call p50 was about 0.019 ms and p95 0.140 ms on this local run
(36 timed calls). These are small-sample local timings, not cross-machine
performance claims. Zero false acceptance here largely reflects abstaining on
everything, not evidence that the rule is generally safe.

### Case-level error analysis

All 12 expected-supported cases were false rejections: `sg_001`–`sg_002`
(direct wording), `sg_003`–`sg_004` (paraphrases), `sg_005` and `sg_012`
(numeric reasoning), `sg_006` (negation wording), `sg_007`–`sg_008` (joint
evidence), `sg_009` (instruction-like content), `sg_010` (date format) and
`sg_011` (component wording). All 12 expected contradictions were missed:
`sg_013`–`sg_014` and `sg_021` (numeric), `sg_015`–`sg_016` (units),
`sg_017`–`sg_018` (negation), `sg_019`–`sg_020` (component identity),
`sg_022` (time), `sg_023` (recommendation) and `sg_024` (revision). Their
wording did not meet the narrow full-sentence/skeleton rules or was explicitly
excluded. `sg_025`–`sg_036` were correctly labeled insufficient. There were
no predicted supported claims, so there were no observed false acceptances;
the 24 false rejections/missed contradictions are excessive abstentions.

## Candidate held-out design and comparison limits

`evals/datasets/semantic_grounding_heldout_candidate_v1.json` contains 30
provisional cases, 10 per label, with different fictional equipment, values and
wording, including conversion, negation, component, multi-passage, conflict,
partial-support, causality and embedded-instruction cases. It was authored after
the initial rule implementation and was structurally validated only: **no verifier
was run against it** and it was not used for rule tuning. Some reasoning templates
necessarily overlap development categories, including empty evidence and
instruction-like content; this is not proof of split independence. Independent
annotation review, duplicate/near-duplicate review, leakage checks and an explicit
freeze are required before calling it a held-out benchmark.

Specific items for later independent annotation review: `sh_002` conflates
capacity with contained volume unless claim wording is read as capacity; `sh_003`
should distinguish completion of cooling from the full cooling process;
`sh_012` is categorized as unit conversion although both values are kPa; and
`sh_013` needs review of power versus current. Candidate case IDs are grouped by
reference class, although they are not sent to verifiers. These concerns were
documented without editing, freezing or evaluating the candidate dataset here.

## Next local NLI candidate — do not download yet

Given limited currently free RAM and no verified CUDA device, start with the
smaller [cross-encoder/nli-MiniLM2-L6-H768 model card](https://huggingface.co/cross-encoder/nli-MiniLM2-L6-H768).
The card reports 82.1M parameters and Apache-2.0; its
[configuration](https://huggingface.co/cross-encoder/nli-MiniLM2-L6-H768/raw/main/config.json)
lists six layers, 514 positions and label order contradiction/entailment/neutral.
FP32 weights alone are approximately 0.31 GiB; runtime, tokenizer, libraries and
activations are additional and unmeasured. CPU execution is the prudent first
plan, with memory and latency measured locally. Roughly 1–3 GiB of working
headroom plus installation/cache space is an estimate, not a tested requirement.

The [DeBERTa-v3-base NLI card](https://huggingface.co/cross-encoder/nli-deberta-v3-base)
reports Apache-2.0, about 0.2B parameters and contradiction/entailment/neutral;
FP32 weights alone are roughly 0.8 GB. The
[BART-large-MNLI card](https://huggingface.co/facebook/bart-large-mnli) reports
MIT and approximately 407M parameters, around 1.6 GB FP32 weights alone; its
[configuration](https://huggingface.co/facebook/bart-large-mnli/raw/main/config.json)
uses contradiction/neutral/entailment order. The card's displayed metadata is not
a substitute for pinning and reviewing the exact immutable revision, license and
dependencies before use. The project environment currently lacks the required
PyTorch/Transformers stack; ONNX or sentence-transformers are alternatives only
after a concrete adapter choice and approval. Do not assume label orders match.

For all candidates, map entailment/contradiction/neutral to supported/contradicted/
insufficient only under an evaluated policy. Truncation and the finite joint input
window can drop a crucial cited passage; naive independent passage scoring can miss
joint support or conflict. NLI training domains differ from industrial manuals,
and numerical reasoning, negation, conflicting sources and prompt-like text need
separate evaluation. Raw scores are not calibrated confidence. The locally
manifested Ollama model could be a later generative comparison only after daemon
availability and its license/revision are verified; no inference was run here.

## Status

The candidate held-out labels are provisional, and neither a frozen semantic
baseline nor production mission integration has been created. M5 remains open.

Final hardening validation: 45 focused rule/runner tests passed. The full offline
suite passed 290 tests, with three skips (Linux-only SIGALRM and unavailable
directory symlinks) and two Starlette deprecation warnings. Ruff lint,
changed-file formatting, mypy and Git diff checks passed. The candidate held-out
file was not changed or run through a verifier in this hardening phase.
