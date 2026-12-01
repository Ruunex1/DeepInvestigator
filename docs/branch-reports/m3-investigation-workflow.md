# M3 branch report: bounded investigation workflow

**Branch:** `feat/m3-investigation-workflow`  
**Outcome:** complete on branch; pending review and merge

## Scope

M3 replaces the single M1 tool loop with explicit workflow stages: validate,
plan, select tool, execute tool, assess evidence, finalize, validate citations,
and report. Missions retain typed plans, errors, evidence, findings, budget use,
status, and report data.

## Safety and recovery

Local JSON checkpoints are written atomically beneath ignored
`data/processed/checkpoints/`. A new service instance can restore a mission.
The workflow bounds steps, tool calls, tokens, elapsed time, and retries. Budget
exhaustion and provider failures return partial reports. Tool outputs are framed
to the provider as untrusted data, and no finding with unresolved evidence IDs is
retained.

## Verified behaviour

The full suite passed with 22 tests. Focused tests cover checkpoint recovery,
resume after interruption, provider outage, tool-budget exhaustion, and the
untrusted-data prompt policy. This is a local synchronous baseline; a job queue
and durable multi-process store remain future work.
