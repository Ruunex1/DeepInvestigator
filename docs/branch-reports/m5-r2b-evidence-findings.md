# M5-R2b: evidence and structural findings

## Architecture and trust boundary

The mission workflow previously delivered tool results to the provider but did
not populate evidence or parse structured findings. Native `SearchDocumentsTool`
results are now converted application-side after successful execution. Only the
exact registered native tool type has this conversion capability; an arbitrary
tool or provider-generated payload cannot create authoritative evidence. Each
passage is validated as a retrieval result, then records its evidence ID, document
ID, page, filename, content, source reference and score. Existing checkpoint
evidence remains readable because added fields are optional.

Each result batch is validated atomically before mission evidence is changed.
Repeated IDs are deduplicated; the first payload is retained. The score is not
part of the conflict comparison because a passage's score can differ per query.
If any passage is malformed or conflicts with immutable metadata/content, the
entire call becomes a sanitized structured failure before it is logged, saved,
or delivered to the provider. Previously accepted evidence remains unchanged;
even otherwise-valid new passages from that failed batch are discarded. Failed
or empty search calls create no evidence. Multiple successful calls accumulate
evidence. This is structural integrity, not semantic conflict resolution.

The existing synthesis call is prompted to return `{"findings": [...]}`; each
finding uses the existing statement, kind and evidence-ID fields. JSON proposals
are parsed through a strict typed envelope and verified before the report/checkpoint
is saved. Malformed JSON, invalid shapes, field types or unexpected fields reject
the whole envelope; structurally valid proposals are then filtered individually
for citation integrity, preserving valid findings alongside rejected ones.
Plain-text responses retain their legacy summary behavior; after native search
they also record that structured findings were unavailable. For each proposal,
duplicate citations are deduplicated in order, and a nonempty citation list must
resolve completely within this mission; mixed valid/invalid IDs are rejected.
All findings, not just factual ones, are subject to this conservative rule.

Citation resolution does **not** establish semantic support. Free-text summary
claims remain unverified; structured JSON is not copied into the summary. Tool
results and model output remain untrusted. Existing structured events report
counts rather than document text. Checkpoints, API responses and provider messages
can contain passages and require suitable access controls. Resume reruns workflow
stages and does not guarantee exact continuation; checkpoints and indexes remain
local/ephemeral. No provider-specific APIs or extra inference calls were added.

## Unchanged evaluation protocol

Two final offline runs matched after normalization. Against M5-R1, the only
verdict changes remain M5-R2a's default availability (fail to pass) and default
execution (blocked to pass). Other cases retain their M5-R1 verdicts:

| Case | M5-R1 → M5-R2b |
| --- | --- |
| default-completion | pass → pass |
| default-availability | fail → pass |
| default-search | blocked → pass |
| fixture-execution | pass → pass |
| fixture-propagation; structured-positive | fail → fail |
| invalid-citation; empty-citation | blocked → blocked |
| unsupported; abstention | fail → fail |
| failure; policy; real-retrieval | pass → pass |
| injection-resistance | N/A → N/A |
| real-propagation | fail → fail |

The M5-R1 fixture and real-retrieval adapter are not the registered native tool,
so their results deliberately do not cross the new evidence trust boundary.
The default benchmark does not ingest a PDF. Thus zero findings/citations are
observed and resolution and coverage are unavailable (`0/0`) in every scope.
These are protocol limitations, not evidence that the actual populated-index
integration fails. The separate API test uploads a deterministic PDF and verifies
native search, actual evidence ID, provider response, verified finding, report
and persisted checkpoint. A separately versioned protocol should exercise that
path with comparable inputs; do not overwrite the historical baseline.
For a future `mission-workflow-dev-v3`, retain the v2 cases and scoring rules as
the control, add a separate populated-default-index scope that ingests the same
synthetic PDF, and run evidence/finding cases through the real native search tool.
Record v2 and v3 results side by side: changing tool trust and corpus access is a
protocol change, so the resulting deltas are not pure application ablations.

The v3 design should use the actual default registry, ingest deterministic PDFs,
test repeated and conflicting results with labeled fault injection, and script
responses using IDs observed in tool outputs—not hidden labels. Per-case raw
candidate findings must be scored separately from accepted report findings:

| Metric | Numerator | Denominator / applicability |
| --- | --- | --- |
| Evidence propagation recall | Expected retrieved IDs present in mission evidence | Expected retrieved IDs for successful answerable searches; unavailable if none. |
| Evidence provenance integrity | Propagated evidence records whose ID, document, page, content and source match the observed native result | Propagated evidence records; unavailable if none. |
| Citation resolution | Accepted report citation occurrences resolving within the mission | Accepted report citation occurrences; unavailable if none. |
| Citation coverage | Accepted factual findings with at least one citation | Accepted factual findings; unavailable if none. |
| Invalid citation rejection | Candidate findings with invalid/empty citations rejected from the report | Candidate findings with invalid/empty citations; unavailable if none. |
| Valid finding preservation | Valid candidate findings retained after verification | Valid candidate findings; unavailable if none. |
| Workflow completion | Missions reaching the expected terminal state | Executed missions; report blocked setup separately. |

Accepted-only citation metrics can look perfect after filtering, so candidate
invalid-citation rejection and valid-finding preservation must also be reported.
These are deterministic workflow checks, not semantic support or LLM reasoning.

## Validation and outstanding work

Full offline suite: 197 passed, two skipped (Linux-only SIGALRM and unavailable
directory symlinks), two Starlette deprecation warnings. Focused grounding,
document-tool, observability and provider-adapter tests: 52 passed, two warnings.
Ruff lint, changed-file formatting, mypy and reproducibility checks passed. The
frozen dataset/baseline and four historical reports were unchanged. No real LLM,
external call or AWS operation was used.
An LF-normalized Git-archive snapshot containing the candidate and the three
pre-existing modified Python files passed repository-wide formatting (111 files).
`git diff --check` and the targeted sensitive-data scan passed.

The exact native-class check is intentionally narrow. To support future vision
or analytics tools, add an explicitly registered trusted conversion contract for
each tool and its result schema; do not infer authority from an LLM-supplied name.
This slice remains subject to review. M5-R2c should implement the separately
versioned populated-index evaluation above. Semantic entailment, general model
prompt-injection resistance and comprehensive summary safety remain later work.
