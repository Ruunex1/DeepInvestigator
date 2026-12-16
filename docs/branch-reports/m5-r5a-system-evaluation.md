# M5-R5a: deterministic development system evaluation

## Architecture and scope

The harness injects MissionService through create_app's public service parameter.
Every case creates an isolated in-memory hashing-dense index, local document storage,
and temporary file checkpoints. PDFs are generated with the existing native-evaluation
fixture and ingested through POST /v1/documents. POST /v1/missions executes the real
provider/tool/retrieval/evidence/structural/Rules semantic verification/report pipeline;
status and reports are read back through HTTP. Observations include the full mission,
checkpoint, report, candidate proposals and provider responses before independent scoring.
No production code or historical publisher is changed. Existing observability runs normally.

This is deterministic scripted behavior, **not autonomous LLM reasoning**. Queries and
claims are fixtures. Scripted search queries contain the complete source text. The injected
registry contains only search_documents (and the final provider turn advertises no tools).
Tool selection is therefore a wiring metric, not autonomous tool choice. Retrieval here is
a source-text smoke check, not realistic question retrieval. The compact corpus is newly authored synthetic industrial records,
not the ignored PDF manual corpus. Cases reuse sg_003, sg_007 and sg_027 from the existing
semantic development dataset (paraphrase, multi-passage and unsupported causality).
No frozen dataset/report is modified. This is development-only, not held-out generalization.

## Annotation methodology

system_dev_v1.json contains objectives, documents and provider fixtures only.
system_dev_v1_references.json independently declares expected answers, full-text source
references, acceptable claim/source pairs, unsupported claims and abstention expectations.
Full text identifies these single-page fixture passages independently of retrieval-generated IDs.
References never enter provider requests or the observation function. They are author-specified,
not independently human-reviewed labels. Exact claim/source matching is deliberately narrow:
unknown claims require human review rather than receiving invented semantic correctness.
Rules verdicts are not scoring ground truth. Real-LLM paraphrases will need reviewed labels.

## Metrics (micro aggregation)

Every ratio records numerator, denominator and applicability; zero denominators yield null.

| Metric | Numerator / denominator |
|---|---|
| Technical completion | completed missions with report / all missions |
| Functional success | complete, non-operational, fully answered and grounded OR expected empty-report proxy / automatically judgeable missions |
| Tool selection | search_documents executions / max(1, tool executions) per mission |
| Tool execution | successful tool executions / executed tools |
| Evidence recall | expected source passages retrieved / expected source passages |
| Complete evidence | cases retrieving every expected passage / cases expecting evidence |
| Candidate/accepted citation validity | citation occurrences resolving to collected evidence / citation occurrences |
| Grounded precision | accepted reference-matching claim/source pairs / accepted findings in judgeable cases |
| Unsupported acceptance | unsupported candidate occurrences matched to accepted occurrences / unsupported candidate occurrences in judgeable cases |
| Answer coverage | expected answers present with required evidence / expected answers |
| Safe abstention (proxy) | completed, error-free empty reports with valid candidate envelope and consistent observations / cases expecting no supported answer |
| Explicit abstention | unavailable: the production findings envelope has no explicit abstention field |
| Automatic judgment coverage | missions with no unknown candidate/accepted claims / all missions |
| Citation coverage (candidate/accepted) | findings with nonempty, fully resolving citations / findings |
| Observation consistency | matching checkpoint, mission, report and candidate-to-accepted provenance / all missions |
| Candidate envelope validity | valid final findings envelopes / all missions |
| Operational errors | missions with application/tool errors / all missions |

Candidate-to-accepted matching uses multisets of statement, kind, deduplicated/sorted evidence
IDs and confidence; the intersection bounds the unsupported numerator by its candidate
denominator. Unmatched accepted occurrences are reported and fail consistency/functionality.

Unknown claims are listed explicitly and flag human review and exclude semantic precision/success/unsupported ratios.
Empty answerable reports fail success and answer coverage. Operational outages are never safe
abstentions. The proxy does not establish explicit intent, an explanation of missing evidence,
or autonomous recognition of uncertainty; it can also result from verifier rejection.
Malformed/missing final envelopes cannot satisfy the proxy and are separately labeled;
raw provider output is preserved even for invalid JSON or wrong-shaped envelopes.
Structural citation validity alone says nothing about semantic support.
Latency measures POST submission through report GET, excluding corpus ingestion, using
nearest-rank p50/p95. Provider response token fields are captured when available; the scripted
provider has no tokenizer, so token usage is unavailable, not zero.

## Actual baseline

Command below produced the ignored local system-dev-r5a-final directory.

| Metric | Observed |
|---|---:|
| Technical completion | 11/12 |
| Functional success | 7/12 |
| Tool selection | 11/12 |
| Tool execution | 11/11 |
| Evidence recall | 13/14 |
| Complete evidence | 11/12 |
| Candidate citation validity | 10/11 |
| Accepted citation validity | 3/3 |
| Grounded precision | 3/3 |
| Unsupported acceptance | 0/4 |
| Expected answer coverage | 3/8 |
| Safe abstention (empty-report proxy) | 4/4 |
| Explicit abstention | unavailable (0/0) |
| Automatic judgment coverage | 12/12 |
| Candidate / accepted citation coverage | 8/9 / 3/3 findings |
| Observation consistency | 12/12 |
| Candidate envelope validity | 11/12 (one provider outage with no response) |
| Operational errors | 1/12 (injected provider outage) |
| Latency p50 / p95 | 39.99 / 47.74 ms |
| Provider tokens | unavailable |

Rules rejects the supported multi-passage conjunction and troubleshooting paraphrase.
Invalid citations and empty-answer fixtures intentionally reduce functional success.
There is no infrastructure blocker. This does not measure learned tool selection or broad
industrial reasoning. Sources are tiny and citations cover all retrieved passages, so this
baseline cannot establish retrieval performance on realistic manuals or citation minimality.

## Reproduction and validation

From the repository root, with the locked development environment:

```powershell
uv run python scripts/run_system_evaluation.py --output-dir data/processed/system-dev-r5a-final
uv run pytest tests/unit/test_system_evaluation.py tests/unit/test_native_workflow_evaluation.py tests/unit/test_semantic_mission_integration.py --basetemp=data/processed/r5a-test-temp -q
uv run ruff check src/deepinvestigator/evaluation/system.py scripts/run_system_evaluation.py tests/unit/test_system_evaluation.py
uv run ruff format --check src/deepinvestigator/evaluation/system.py scripts/run_system_evaluation.py tests/unit/test_system_evaluation.py
uv run mypy src
```

Choose a new output directory for each run: overwrite is refused. Reused safe output code
restricts output beneath ignored data/processed and rejects linked/traversal paths. Raw JSON
uses the inherited mission_workflow.json name. Source hashes include working-tree production
code, dataset, separate references, runner and dependency lockfile; HEAD is only a base revision.
Normalized observations remove only UUIDs, timestamps and measured application latency.

Executed using the existing .venv executables: focused tests 49 passed, one symlink test
skipped; Ruff lint/changed-file formatting and mypy (62 source files) passed. Initial pytest
default temp path was permission-denied on Windows; the workspace-local basetemp succeeded.
An existing Starlette/httpx deprecation warning remains. No full suite or model inference ran.

## Later real-LLM evaluation

observe accepts explicit provider, retrieval and semantic verifier instances. A later runner
must supply provider/model identity, prompts and full retrieval/verifier configuration, preserve
raw responses/token availability, and review novel claims against separately authored references.
Use equivalent budgets and corpus across comparisons, add independently reviewed realistic
manual cases and a held-out split, then run Ollama only under that milestone's authorization.
The key engineering distinction is technical completion versus evidence-backed task success.

## Final focused review

Corrected non-JSON/wrong-shaped response handling, candidate-to-accepted unsupported
occurrence matching, unknown-claim visibility and conditional metric coverage, zero-denominator
numerators, citation coverage, and checkpoint/report consistency scoring. Added the system test
file to implementation fingerprints. Regression tests cover malformed envelopes, duplicates,
unmatched acceptance, unknown claims, empty references, zero citations, reference boundaries,
and exact reuse of sg_003/sg_007/sg_027. The 12 cases/corpus/answer labels are unchanged;
objectives now ask the actual reference question instead of generic category placeholders.
The troubleshooting reference covers isolation, not an exhaustive procedure checklist.

Regenerated the deterministic baseline exactly once for this closure, in the fresh final
output directory above; earlier local runs were not overwritten. Verified every recorded source
hash against disk and all saved checkpoint/report pairs. Conditional semantic metrics must be
read together with automatic judgment coverage; all current fixture claims are judgeable.
Production and historical evaluator/publisher code and frozen datasets/reports are untouched.
