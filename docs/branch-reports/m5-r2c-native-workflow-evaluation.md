# M5-R2c: native mission workflow development evaluation

## Protocol and dataset

`native-mission-eval-v2` uses the independently versioned
`evals/datasets/mission_native_workflow_dev_v2.json`. Each case constructs the
default app with an isolated retrieval service, ingests two deterministic,
fictional text PDFs through the API and runs the actual mission service with the
native registry and isolated checkpoints. The scripted provider only receives
the objective and actual tool messages; when generating citations it selects
observed IDs, not reference labels. It records its actual final output before
the application filters findings. No expected evidence or findings are injected
into mission state. The development cases are deterministic workflow probes,
not measurements of generative reasoning or industrial task accuracy.

The 14 cases cover retrieval and provenance, multiple passages, multiple calls,
deduplication and score changes, empty results, unknown/empty/mixed/duplicate
citations, mixed findings, malformed output, budget exhaustion and persistence.
The three explicitly labeled fault cases inject retrieval failure, malformed
native results and conflicting IDs while retaining the actual native boundary.
Fault cases do not measure natural model or retrieval failure rates.

## Scoring and applicability

The scorer captures native tool outputs **before** mission evidence filtering,
independently validates each batch and uses those eligible IDs as the propagation
denominator. It compares expected sanitized tool results with recorded results;
incorrect rejection cannot remove a successful valid batch from the denominator.
It parses candidate JSON independently, uses declared case expectations and
observes the mission/report/checkpoint rather than calling the production
citation verifier. Any missing required observation is blocked. Candidate and
accepted findings are scored separately. A malformed envelope is not a valid
empty response. Citation references are counted as occurrences, including
duplicates; evidence IDs are counted uniquely per mission. Accepted findings are
matched to candidate findings after citation deduplication. No semantic support,
retrieval relevance or factual correctness is inferred.

All metrics carry numerator, denominator, value and applicability. A zero
denominator means unavailable, not 100%. Micro-aggregation sums counts across
cases; no macro score is computed.

| Metric | Numerator / denominator |
| --- | --- |
| Evidence propagation | Unique eligible returned IDs collected / unique IDs from independently validated pre-filter native batches. |
| Evidence provenance | Collected records matching actual ID, document, page, filename, content, source and the first accepted score / collected records. Later query-dependent score changes do not constitute conflicts. |
| Candidate citation resolution | Candidate citation occurrences resolving to mission evidence / candidate citation occurrences. |
| Candidate citation coverage | Parseable factual candidates with a citation / parseable factual candidates. |
| Invalid finding rejection | Structurally invalid candidate findings absent from report / structurally invalid candidates. |
| Valid finding preservation | Valid candidate findings retained / valid candidates. |
| Accepted citation resolution | Accepted citation occurrences resolving to mission evidence / accepted citation occurrences. |
| Accepted citation coverage | Accepted factual findings with a citation / accepted factual findings. |
| Envelope validity | Valid envelopes / responses expected to satisfy the JSON contract; the budget-exhausted case is excluded. |
| Workflow completion | Expected terminal state / executed case; separate ordinary-completion and controlled-outcome counts are included. |

The independent metric examples test duplicate IDs, duplicate citations,
invalid and empty citations, zero denominators, positive/negative outcomes and
malformed JSON. Accepted-only results can look perfect because invalid findings
are filtered; inspect the candidate and rejection metrics alongside them.

## Actual local results

Two fresh runs yielded identical normalized reports. All 14 cases passed their
declared deterministic checks: 11 ordinary and three fault-injection cases;
zero failed, blocked or not applicable. The ordinary budget-exhaustion case
expects that terminal state, not completion. Case IDs: `native-single`,
`native-multicite`, `native-repeated`, `native-empty`, `unknown-citation`,
`empty-citation`, `mixed-citations`, `duplicate-citations`, `mixed-findings`,
`malformed-envelope`, `tool-failure`, `malformed-result`,
`conflicting-identity` and `budget-exhaustion`.

| Micro metric | Result |
| --- | ---: |
| Evidence propagation | 20/20 |
| Evidence provenance | 20/20 |
| Candidate citation resolution | 9/12 |
| Candidate citation coverage | 9/10 |
| Invalid finding rejection | 4/4 |
| Valid finding preservation | 6/6 |
| Accepted citation resolution | 7/7 |
| Accepted citation coverage | 6/6 |
| Structured envelope validity | 12/13 |
| Expected workflow outcome | 14/14 |
| Ordinary successful completion | 10/10 |
| Controlled/failure outcome | 4/4 |

The intentionally malformed response accounts for the invalid envelope; this
is not a natural model error rate. Fault and controlled cases must not be used
as estimates of production reliability.

## Independent audit and per-case reconciliation

The initial scorer used the application's post-filtered tool results for
eligibility; this could conceal an incorrectly rejected successful batch. The
revised oracle captures native outputs before filtering, independently applies
atomic batch eligibility, verifies recorded tool outcomes and counts every
eligible unique ID even if the application drops it. A negative test confirms
an incorrectly rejected batch contributes `0/1` recall and fails. Additional
independent negative observations cover missing, unexpected, modified and
duplicate evidence, changed metadata, incorrect acceptance/rejection, finding
substitution, missing/malformed candidate output, lifecycle, report, checkpoint
and budget inconsistencies. No production defect was observed in these runs.

Each row below passed the common assertions: expected lifecycle and tool statuses,
evidence/finding counts, independently expected tool outcomes, evidence identity
and provenance, finding preservation/rejection, report/checkpoint consistency,
budget accounting and envelope applicability. The repeated-query row additionally
asserts a query-dependent score change. `P` means propagation and provenance;
`CR`/`CC` candidate citation resolution/coverage; `IR` invalid rejection; `VP`
valid preservation; `AR`/`AC` accepted citation resolution/coverage; `EV`
envelope validity; `W` expected lifecycle. All entries are numerator/denominator;
unlisted metrics are unavailable for that case. `O` is ordinary completion and
`C` is controlled/expected-failure outcome.

| Case / scenario | Scope | Expected / actual lifecycle | Assertions | Verdict | Applicable metric contributions |
| --- | --- | --- | --- | --- | --- |
| native-single: one finding | ordinary | completed / completed | common | pass | P 2/2; CR 1/1; CC 1/1; VP 1/1; AR 1/1; AC 1/1; EV 1/1; W 1/1; O 1/1 |
| native-multicite: two citations | ordinary | completed / completed | common | pass | P 2/2; CR 2/2; CC 1/1; VP 1/1; AR 2/2; AC 1/1; EV 1/1; W 1/1; O 1/1 |
| native-repeated: duplicate IDs, changed scores | ordinary | completed / completed | common + score change | pass | P 2/2; CR 1/1; CC 1/1; VP 1/1; AR 1/1; AC 1/1; EV 1/1; W 1/1; O 1/1 |
| native-empty: no results | ordinary | completed / completed | common | pass | EV 1/1; W 1/1; O 1/1 |
| unknown-citation | ordinary | completed / completed | common | pass | P 2/2; CR 0/1; CC 1/1; IR 1/1; EV 1/1; W 1/1; O 1/1 |
| empty-citation | ordinary | completed / completed | common | pass | P 2/2; CC 0/1; IR 1/1; EV 1/1; W 1/1; O 1/1 |
| mixed-citations | ordinary | completed / completed | common | pass | P 2/2; CR 1/2; CC 1/1; IR 1/1; EV 1/1; W 1/1; O 1/1 |
| duplicate-citations | ordinary | completed / completed | common | pass | P 2/2; CR 2/2; CC 1/1; VP 1/1; AR 1/1; AC 1/1; EV 1/1; W 1/1; O 1/1 |
| mixed-findings | ordinary | completed / completed | common | pass | P 2/2; CR 1/2; CC 2/2; IR 1/1; VP 1/1; AR 1/1; AC 1/1; EV 1/1; W 1/1; O 1/1 |
| malformed-envelope | ordinary | completed / completed | common | pass | P 2/2; EV 0/1; W 1/1; O 1/1 |
| tool-failure | fault injection | completed / completed | common | pass | EV 1/1; W 1/1; C 1/1 |
| malformed-result | fault injection | completed / completed | common | pass | EV 1/1; W 1/1; C 1/1 |
| conflicting-identity | fault injection | completed / completed | common | pass | P 2/2; CR 1/1; CC 1/1; VP 1/1; AR 1/1; AC 1/1; EV 1/1; W 1/1; C 1/1 |
| budget-exhaustion | ordinary | budget_exhausted / budget_exhausted | common; no envelope | pass | W 1/1; C 1/1 |

Summing the case contributions gives the aggregate table above. Candidate
resolution's 12 references include both occurrences of a duplicate citation and
three unresolved occurrences across the unknown/mixed cases. Filtering rejects
four invalid findings and deduplicates one accepted duplicate, leaving seven
accepted citation occurrences. The malformed response is `EV 0/1`, not a
successful empty envelope; the budget case has no applicable envelope.

## Reproduction, provenance and comparability

```powershell
uv run python scripts/run_native_mission_workflow_evaluation.py --output-dir data/processed/native-run-01
uv run python scripts/run_native_mission_workflow_evaluation.py --output-dir data/processed/native-run-02
```

The runner reuses the historical output-path guard: outputs require a new
directory beneath ignored `data/processed` and do not overwrite existing files.
JSON retains synthetic observations and raw checkpoint data; Markdown reports
case decisions and metric counts. Normalization excludes mission IDs, creation
times and application elapsed time. The report records provider/model identifiers,
retrieval configuration, default budget, dataset hash, Git base revision, dirty
state and input source hashes; HEAD alone is not proof of uncommitted inputs.

The unchanged historical protocol produced 7 passed, 5 failed, two blocked and
one not applicable in two matching normalized runs. It uses different tool and
corpus access and must not be compared as an equivalent aggregate with this
protocol. Future provider comparisons should use reviewed shared cases, equal
budgets, prompts and data, record actual provider/model versions and repeated
runs, and separate scripted faults from natural model behavior. The current
scripted response templates and exact structural reference checks require
adaptation and human-reviewed alternatives before treating live models fairly.

## Local validation

The full offline suite passed: 220 passed, three skipped (the Linux-only SIGALRM
test and two tests requiring unavailable directory-symlink creation), two
Starlette deprecation warnings: one for `httpx` with Starlette's test client and
one for a deprecated FastAPI HTTP status constant. The focused native evaluator,
native integration and offline provider-adapter run passed 50 tests with one
skipped symlink test and one deprecation warning. Ruff lint, changed-file
formatting and mypy passed.
An LF-normalized Git-archive snapshot containing the candidate and existing
modified Python files passed repository-wide formatting for 115 files. Protected
historical files and their hashes remained unchanged; `git diff --check` and a
targeted sensitive-data scan passed. No dependencies or production behavior were
changed.

## Frozen baseline publication and remaining work

The [frozen V2 development baseline](../../evals/reports/mission_native_workflow_dev_v2_baseline.json)
was published after explicit operator approval. Its SHA-256 is
`f04f11a9d92a3d02920dc5f3f6acbd0b20ca393dbf327f14356f76da0456feb3`.
The separate
`scripts/freeze_native_mission_workflow_baseline.py` verifies two independent
reports, normalized equality, the exact clean evaluator revision, committed
source fingerprints, dataset/protocol/configuration, case decisions and metric
counts. It rejects unsafe input paths and aliases and uses exclusive creation at
the fixed tracked baseline path. It hashes free-text evidence and identifiers in
its projection. The CLI requires `--confirm-publication` and refuses to replace
an existing baseline. A repeat publication was refused and its hash was unchanged.

Two reports were generated from a clean detached checkout of evaluator commit
`bc6b94ae81cf5bfdb282547f577714c6b03c48ec`, using the existing locked
environment with imports verified from that checkout. Their normalized results,
case verdicts and metric counts match the tables above. The checkout was clean
before and after; raw reports were retained under ignored
`data/processed/m5-r2c-clean-evaluation/` before the temporary worktree was
removed. Their reported source fingerprints were verified against that revision.

The operator-approved publication command was:

```powershell
uv run python scripts/freeze_native_mission_workflow_baseline.py --run-a data/processed/m5-r2c-clean-evaluation/clean-run-01/mission_workflow.json --run-b data/processed/m5-r2c-clean-evaluation/clean-run-02/mission_workflow.json --confirm-publication
```

Preparation validation: publisher and native-evaluator focused tests passed
36 tests with one platform symlink skip and one Starlette warning. The full
offline suite passed 233 tests, three platform skips and two deprecation
warnings. Hashes and deterministic checks do
not provide cryptographic attestation that report files came from an honest
runner; review and controlled report handling remain important.

To avoid circular revision references, the evaluator and dataset were committed
first and evaluated at the clean revision above. The publication commit adds the
artifact, whose provenance names the evaluated revision, not that publication
commit. PR integration remains pending. Earlier development runs recorded base
`60f5cc577d8d45e875872b3e9e5fd0260293cab7` with dirty source and are not the
clean-revision reports intended for publication.

The local PDFs are tiny and synthetic, the result set is development-only, and
the scorer does not measure entailment, factual accuracy or calibrated confidence.
M5 remains incomplete.
