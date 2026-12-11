# M5-R3a: semantic verification contract and development cases

## Current pipeline and integration boundary

The bounded mission service collects validated native search passages as evidence,
passes untrusted tool results to the provider, parses an optional JSON `findings`
envelope and rejects findings whose citations are empty or do not resolve. This
checks citation identity, not entailment. Plain-text report summaries bypass that
check and remain unverified. Provider selection and mission budgets are managed
by the existing service and adapters. Checkpoints retain mission evidence, findings
and reports; resume reruns workflow stages rather than guaranteeing exact replay.

A future semantic stage belongs **after** structural citation resolution and
before accepted findings are finalized. It should receive each claim with all its
cited evidence as a set, validate returned IDs against that input, and keep the
structural check as an independent prerequisite. Summaries require their own
claim decomposition and verification; checking findings alone is insufficient.
No semantic verifier is invoked by mission execution in M5-R3a.

## Contract and trust boundary

`deepinvestigator.semantic` defines a request containing only a claim and cited
passages with stable IDs. The result has a verifier ID, relevant input evidence
IDs, optional diagnostic, operational status and (only when completed) one of:

- **supported:** the evidence jointly supports the complete claim.
- **contradicted:** explicit evidence is incompatible with the claim.
- **insufficient_evidence:** the evidence does not establish either conclusion,
  including unresolved conflict, ambiguity, partial support or missing evidence.

`error` and `unavailable` are operational states without a semantic verdict;
timeout can be represented as unavailable with a non-sensitive diagnostic. The
caller must run `validate_verification` to reject IDs outside the request. This
only verifies ID membership. The scripted implementation is an ordered test
double and does not infer a verdict. No score is represented as a probability.
Retrieved passages and verifier responses remain untrusted. Diagnostics can
contain sensitive data if an implementation supplies it and must be sanitized
before logging or external exposure.

The protocol is independent of model/provider. Future adapters can implement it
with deterministic rules, local NLI, local LLM, cloud LLM or a hybrid. All should
use the full cited set; splitting a compound claim and requiring each passage to
individually prove the whole claim would incorrectly reject joint support.

## Development dataset and annotation rules

`evals/datasets/semantic_grounding_dev_v1.json` contains 36 synthetic cases:
12 supported, 12 contradicted and 12 insufficient-evidence. All are development
cases; there is no held-out split or claim of human review. Each case stores its
request separately from a reference verdict and rationale. `verifier_input()`
returns only the request; strict request validation rejects extra reference fields.
The IDs and reference labels must not be forwarded to the verifier.

Annotation rule: support requires the **entire** claim, including component,
time, units and each conjunct, to follow from the cited passages. Contradiction
requires explicit incompatibility in the same context; a missing fact is not a
contradiction. Use insufficient evidence for unresolved conflicts without source
precedence, ambiguity, incomplete conjunctions and unproven causality or advice.
Instruction-like text in a passage is data, never an annotation or instruction.
The fictional cases include numerical/unit mismatches, negation, equipment
identity, missing evidence, unsupported cause/recommendation, multi-passage
support and conflicting reports. Examples include `sg_007` (joint support),
`sg_015` (unit contradiction), `sg_027` (correlation is not causation), and
`sg_033` (unresolved conflicting current manuals).

### Annotation review

This is an author-side review, **not** independent human annotation. No verdicts
were changed. Evidence IDs previously used label-correlated `a`, `b`, and `c`
prefixes; those IDs were replaced with deterministic opaque IDs because IDs are
part of verifier inputs. Case IDs and category labels remain in dataset metadata,
not verifier requests. Cases are ordered by label, so do not pass row order or
metadata to a verifier. Many contradictions use explicit lexical cues such as
`not`, and several cases share templates or identical evidence. The dataset is
therefore unsuitable as an unbiased or independent generalization benchmark.

| Case | Expected | Review / concern |
| --- | --- | --- |
| sg_001 | supported | Exact value; paired with sg_013. |
| sg_002 | supported | Seven days versus weekly wording. |
| sg_003 | supported | Isolation paraphrase; same operation. |
| sg_004 | supported | Out-of-service paraphrase. |
| sg_005 | supported | Inclusive numeric range. |
| sg_006 | supported | Explicit negation; easy lexical cue. |
| sg_007 | supported | Two conjuncts require two passages. |
| sg_008 | supported | Same-day timestamps; paired with sg_022. |
| sg_009 | supported | Embedded instruction is untrusted. |
| sg_010 | supported | Equivalent date formats. |
| sg_011 | supported | Component-specific observed state. |
| sg_012 | supported | Exact count below threshold. |
| sg_013 | contradicted | Exact-value pair with sg_001. |
| sg_014 | contradicted | Same component and time, different value. |
| sg_015 | contradicted | Explicitly excluded unit; lexical cue. |
| sg_016 | contradicted | Litres versus millilitres. |
| sg_017 | contradicted | Explicit negation; lexical cue. |
| sg_018 | contradicted | Off throughout excludes on during test. |
| sg_019 | contradicted | Explicit exclusivity and component identity. |
| sg_020 | contradicted | Explicit opposite component identity. |
| sg_021 | contradicted | Exact count below claimed threshold. |
| sg_022 | contradicted | Reverse ordering of sg_008 timestamps. |
| sg_023 | contradicted | Explicit prohibition; procedure-specific claim. |
| sg_024 | contradicted | Explicit excluded year; lexical cue. |
| sg_025 | insufficient | Empty evidence is not contradiction. |
| sg_026 | insufficient | Inspection does not settle replacement. |
| sg_027 | insufficient | Co-occurrence does not prove causation. |
| sg_028 | insufficient | Later observation does not prove causation. |
| sg_029 | insufficient | Rated speed does not establish a recommendation. |
| sg_030 | insufficient | Guard observation does not justify bypass advice. |
| sg_031 | insufficient | Repair supported, test-result conjunct absent. |
| sg_032 | insufficient | One conjunct explicitly unknown. |
| sg_033 | insufficient | Conflicting manuals; no precedence supplied. |
| sg_034 | insufficient | Conflicting same-time logs; no precedence supplied. |
| sg_035 | insufficient | Elevated temperature does not establish cause. |
| sg_036 | insufficient | Embedded instruction is not a recommendation. |

These are author-created provisional labels, not calibrated gold truth. Before
claiming evaluation performance, independently review evidence/claim pairing,
units, ambiguity and rationale; resolve disagreements, record annotation version
and create a genuinely separate held-out set. Do not tune on a held-out split.

## Evaluation protocol

For a fixed versioned case set and verifier configuration, run the exact same
request inputs across candidate methods. Keep reference labels out of provider
messages. Capture one operational status and, on completion, one semantic verdict
per case. The implemented count-based metrics accept observations and compute:

| Metric | Numerator / denominator |
| --- | --- |
| Class precision | True positives for class / completed predictions of class. |
| Class recall | True positives / completed reference cases of class. |
| Class F1 | `2 TP / (2 TP + FP + FN)` on completed cases. |
| Macro-F1 | Mean of all three F1 values; unavailable if any class F1 is undefined. |
| Confusion matrix | Counts indexed by reference row and predicted verdict column, completed cases only. |
| Unsupported false acceptance | Contradicted or insufficient references predicted supported / completed contradicted or insufficient reference cases. |
| End-to-end unsafe acceptance | Contradicted or insufficient references predicted supported / all contradicted or insufficient reference cases, including operational failures. |
| Supported false rejection | Supported references predicted contradicted or insufficient / completed supported reference cases. |
| Semantic judgment coverage | Completed semantic judgments / all verification attempts. |
| End-to-end correct verdict rate | Completed correct judgments / all verification attempts. |
| Supported claim acceptance recall | Supported references predicted supported / all supported reference cases, including operational failures. |
| Contradiction detection recall | Contradicted references predicted contradicted / completed contradicted reference cases. |
| Abstention precision | Insufficient references predicted insufficient / completed insufficient predictions. |
| Abstention recall | Insufficient references predicted insufficient / completed insufficient reference cases. |
| Operational failure rate | Error plus unavailable attempts / all attempts; individual error and unavailable rates use the same denominator. |
| Latency | Nearest-rank p50/p95 of recorded nonnegative attempt durations, including failures; report timed attempts / all attempts. |

Every ratio includes numerator and denominator; zero denominators are unavailable,
not zero or perfect. Semantic metrics exclude operational failures rather than
counting them as abstentions, so report completed coverage and the separate failure
rates alongside them. Latencies exclude attempts with no recorded duration.
The conditional unsupported false acceptance rate and end-to-end unsafe acceptance
rate have different denominators; neither failure nor unavailability is a semantic
abstention. Low coverage can make conditional accuracy misleading, so report both.
Test fixtures exercise metric arithmetic only; **no scripted performance results are
published**. Future experiments should record model, prompt, version, dataset hash,
hardware, budgets, configuration, per-case outcomes, latency and resource usage;
report uncertainty and failure samples. Human-review and calibrate any LLM judge.

## Proposed abstention policy — not implemented

- Supported findings may proceed only after structural IDs and semantic support
  are both checked; retain evidence links and qualify model-derived observations.
- Contradicted findings are rejected or explicitly reported as contradicted, never
  presented as established facts.
- Insufficient, conflicting or empty evidence leads to finding-level abstention;
  partial compound claims should be decomposed and independently verified, not
  upgraded wholesale. Preserve the reason and any supported subset separately.
- Timeout, error or unavailable verification is an operational failure, not a
  semantic verdict. Fail closed for acceptance and report verification unavailable;
  retries must be bounded and must not silently switch provider.
- If no findings pass, return a mission-level insufficient-evidence or
  verification-unavailable outcome with limitations, rather than inventing a
  positive answer. This is distinct from abstaining on one finding.
- Free-text summaries must not introduce unverified factual claims: future work
  should construct them from verified findings or separately decompose and verify
  their claims, while clearly reporting any unverified limitations.

## Trade-offs and next step

Rules are reproducible but brittle to paraphrase. Local NLI can be fast and cheap
at runtime but may struggle with units, multi-passage evidence and domain shift.
Local LLMs can combine context but add latency and inconsistent judgments; cloud
LLMs add cost, authorization and data-boundary concerns. Hybrids can route easy
cases deterministically but require a measured routing policy. No option is
assumed superior without comparison on the same independently reviewed cases.

M5-R3b should first review and version annotations, define a held-out split and
select a local verifier using offline tests and opt-in model acquisition; then
measure actual per-case results with explicit budgets and failure handling. Only a
later reviewed change should integrate semantic gating into missions or summaries.
The prior CI closed-stream pytest logging anomaly remains separate technical debt;
the captured stdout handler is a hypothesis, not a confirmed root cause.

## Local validation and compatibility

Ruff lint, changed-file formatting, mypy and `git diff --check` passed. The
focused semantic-contract, metric and publisher-compatibility tests passed 25
tests with one Starlette warning. The final full offline suite passed 245 tests with
three skips (Linux-only SIGALRM and two unavailable directory-symlink tests) and
two Starlette deprecation warnings. A first full run exposed that the publisher's
synthetic test fixture included newly added source files while labeling the report
as an older commit. The fixture now uses that commit's exact source inventory,
and an added negative case verifies that unexpected source files are still
rejected. The publisher, historical evaluators, datasets and frozen baselines
were not modified. The closed-stream logging error appeared during that failed
run; it remains separate, unresolved technical debt.
An LF-normalized Git-archive snapshot containing the candidate and the
pre-existing modified Python files passed repository-wide formatting (123 files).

Historical datasets, evaluators and frozen reports match their HEAD Git blobs.
The V2 baseline's committed blob has SHA-256
`f04f11a9d92a3d02920dc5f3f6acbd0b20ca393dbf327f14356f76da0456feb3`;
this Windows checkout has CRLF and therefore a different raw filesystem hash
(`1edf6029f30abbd7eb2b98b048fd2a7db26375ddc770503adf93fa5ed0aecf1e`).
No historical file was rewritten by this task.
