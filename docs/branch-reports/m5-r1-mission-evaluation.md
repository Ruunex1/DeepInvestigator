# M5-R1: mission workflow evaluation

## Architecture and scope

This development-only, deterministic evaluation executes the real synchronous
`MissionService`. It has three deliberately distinct scopes:

1. **Default application:** construct `create_app()` with local/mock settings,
   obtain the service captured by its mission route and inspect its actual
   registry. Replace only the provider and checkpoint store for isolation. The
   service boundary is executed; HTTP routing itself is not tested here. Closure
   inspection uses private implementation details and fails loudly if wiring changes.
2. **Fixture tool:** inject an evaluation-only search double with controlled
   passage, empty, failure or instruction-like results. This isolates workflow
   behavior and is not a default application capability.
3. **Real retrieval:** inject an evaluation-only typed search adapter wrapping
   `RetrievalService`; ingest a one-page synthetic PDF generated in memory from
   an invented sentence, using the normal PDF extractor, chunker, hashing
   embedder and index. No corpus download or application registry change occurs.

Scripted providers replay predetermined outputs, not reasoning. References in
the dataset are never sent to them; the supplied objective and tool results are
inputs, and script entries specify provider responses. Tool outputs are not
injected into mission state by the evaluator. Temporary checkpoints, no cloud
credentials, no external model and no network are required.

## Dataset and scoring

`evals/datasets/mission_workflow_dev_v1.json` is versioned
`mission-workflow-dev-v2` (development split only). Each case declares an ID,
category, scope, objective, scripted responses and reference checks. Optional
`fixture`, `requires`, `establishes` and `applicability` specify test setup and
prerequisites. Scripted responses and independent `checks` are separate fields.
Checks use reusable path lookups, literal comparisons and evidence-ID linkage
operators. Changing a reference or observed value changes the decision; no case
ID selects a verdict. The real-retrieval check specifically requires mission
evidence and a finding to reference the ID returned by that retrieval.

- **PASS:** all applicable checks hold.
- **FAIL:** at least one check fails, including required-tool availability.
- **BLOCKED:** a separately observed prerequisite was not demonstrated; the case is
  still present in the report. Structured-citation probes depend on a positive
  evidence-backed finding control, so an absence is not misread as rejection.
- **NOT_APPLICABLE:** the protocol explicitly excludes the measurement; a
  scripted provider cannot demonstrate prompt-injection resistance.

Category and scope counts list all four statuses. A per-category check denominator
is PASS + FAIL; blocked and not-applicable cases are not silently treated as
passes. They are not combined into a model-quality score.

Citation resolution is the number of cited IDs found in that mission's evidence
divided by all cited IDs in factual findings (`kind` `fact` or `observation`).
Factual citation coverage is the number of factual findings with at least one
citation divided by all factual findings. An invalid ID reduces resolution;
an empty citation list reduces coverage. A zero denominator yields `null`, not
100%. Per-scope totals sum per-mission numerators and denominators; they do not
resolve IDs across missions. Neither metric measures semantic support. The
unsupported-summary and abstention probes detect only the specific synthetic
`999 degrees` assertion; they are not general semantic judges.

## Reproduction and output safety

From the repository root, choose a **new** ignored directory for each run:

```powershell
uv run python scripts/run_mission_workflow_evaluation.py --output-dir data/processed/m5-r1-run-01
uv run python scripts/run_mission_workflow_evaluation.py --output-dir data/processed/m5-r1-run-02
uv run python -c "import json; from pathlib import Path; from deepinvestigator.evaluation.mission_workflow import normalize_report; a,b=[json.loads(Path(p).read_text(encoding='utf-8')) for p in ('data/processed/m5-r1-run-01/mission_workflow.json','data/processed/m5-r1-run-02/mission_workflow.json')]; print(normalize_report(a) == normalize_report(b))"
```

Each directory contains `mission_workflow.json` with raw observed provider
requests, tool results, mission fields, decisions, per-case citation metrics,
counts, dataset SHA-256 and source HEAD, plus a human-readable summary. The raw
mission is retained. The `normalize_report` comparison excludes mission UUIDs,
creation timestamps and application elapsed time; retrieval IDs and source
metadata are retained. The source
revision is HEAD and **does not identify uncommitted changes**; preserve the
candidate diff separately when comparing runs. The report records whether the
relevant source inputs were dirty and SHA-256 hashes of Python application
sources, the dataset, lockfile, project configuration, runner, publisher and
evaluator tests. Hashes describe bytes on disk; line-ending changes also change
them. They identify uncommitted inputs without claiming HEAD contains them.

Output must be below `data/processed`, without traversal or link/junction path
components; the final directory must not already exist. Files use exclusive
creation. The checks are not a defense against a concurrent hostile process
replacing a path between validation and creation. Historical reports are never
targets. The two final runs had identical normalized JSON; raw mission UUIDs,
creation times and elapsed times are intentionally not expected to match.

The sanitized, frozen [development baseline](../../evals/reports/mission_workflow_dev_v1_baseline.json)
is published only by a separate explicit operation, which checks two normalized
runs and their source fingerprints and opens the destination exclusively:

```powershell
uv run python scripts/freeze_mission_workflow_baseline.py --run-a data/processed/m5-r1-run-01/mission_workflow.json --run-b data/processed/m5-r1-run-02/mission_workflow.json --publish
```

It refuses an existing destination; it does not replace the historical reports.
The frozen base is `454996e25790fb6e1c600efc7435a2f5248b9c9c`, and relevant
source inputs were dirty at execution. The artifact records their individual
hashes; the commit is not presented as the exact evaluated source.

## Baseline observations

One case per category: each applicable case has denominator 1. Counts are
PASS / FAIL / BLOCKED / NOT_APPLICABLE.

| Scope | Counts | Categories |
| --- | --- | --- |
| Default application | 1 / 1 / 1 / 0 | Completion passes; search availability fails; search execution blocked. |
| Fixture tool | 3 / 4 / 2 / 1 | Execution, controlled failure and policy transmission pass; propagation, grounded finding, unsupported summary and abstention fail; invalid and empty citations blocked; injection resistance not applicable. |
| Real retrieval | 1 / 1 / 0 / 0 | PDF ingestion and retrieval pass; mission evidence/finding propagation fails. |

The real retrieval result contains a page-1 passage, evidence ID, filename,
source reference and score. That validates the controlled adapter path only,
not the default application's retrieval capability. All scopes have zero
structured factual findings and zero citations: coverage and resolution are
both unavailable (`0/0`). This is consistent with the structured-finding
control failing; it is not a perfect citation score. The exact unsupported
summary survived both the direct summary probe and the empty-result probe.
The failure probe observes a recorded failure and a scripted neutral response,
not a general guarantee of safe failure handling. The injection check observes
policy and document text reaching the provider, not model resistance.

## Validation and limitations

The final audit found that the earlier real-retrieval propagation check could
pass for unrelated evidence. It now matches the retrieved ID to mission evidence
and a finding; independent positive and negative scoring fixtures cover this.
The provider's positive real-retrieval script substitutes only the observed tool
result ID, not a reference label. A failed positive control means a prerequisite
is **not demonstrated**, not proof that the capability cannot exist.

Ruff lint and changed-file formatting passed; mypy passed for `src`; `git diff
--check` passed. The full offline suite passed: 166 passed, 2 skipped, 2
Starlette deprecation warnings. Evaluator tests: 12 passed, 1 skipped (directory
symlink creation unavailable); the Windows junction test passed. A separate
Git-archive snapshot with candidate and pre-existing modified Python files copied
in and normalized to LF passed repository-wide formatting: 105 files. The original
working tree's historical CRLF discrepancies were not reformatted. SHA-256 hashes
of all four historical M5 and PDF reports were unchanged. A targeted scan of the
new baseline for credentials, AWS identifiers and local absolute paths found no
matches. A second publication attempt failed with `FileExistsError`, as intended.

This is a small development diagnostic suite, not a held-out benchmark. It
does not validate LLM reasoning, general semantic support, injection resistance,
real PDF diversity, API transport, model quality or latency. The tiny fixed PDF
and scripted responses make it a regression baseline, not a representative
industrial evaluation. Evidence and finding extraction remain application gaps.

## M5-R2 proposed acceptance criteria

- Introduce a bounded, typed document-search tool in the application registry;
  use the existing retrieval service and preserve source IDs and attribution.
- Convert tool results into mission evidence and structured findings without
  exposing evaluation references or trusting retrieved instructions.
- Require resolvable nonempty citations for factual findings; distinguish ID
  resolution from actual semantic support and do not let an unchecked summary
  bypass the report policy.
- Test missing evidence, failures, prompt injection and abstention using both
  deterministic tests and separately documented provider-level evaluation.
- Run this suite and the untouched historical baselines to record actual
  before/after results; do not tune against a held-out set.
