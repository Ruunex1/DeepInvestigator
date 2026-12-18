# Bounded iterative mission execution (M5-R6e.1)

## Policy and flow

`MissionService(iterative=True, max_rounds=4)` opts newly created missions into
iteration; default construction remains the historical single tool-selection
round followed by a schema-requested final completion. Existing evaluations,
Mock and AWS smoke configuration retain that default. No provider changes,
frameworks, evidence modalities or report schema changes are required.

Iteration sends the existing policy and objective, appends each assistant tool
batch followed by one correlated tool-result message per call, then requests
another tool-enabled completion. Arguments may depend on preceding results.
No-tool output finalizes without another completion. Final JSON uses the same
findings parsing, structural citation checks and semantic verifier as legacy
execution. Selection requests do not impose a findings schema because they may
request tools; the existing system policy specifies JSON on finalization.

## Bounds and accounting

The round limit includes the final no-tool selection request, but not retries.
Steps, tool attempts, reported tokens, retry attempts and elapsed runtime are
mission-wide. Each selection consumes a step, as does each tool execution;
validation and reporting retain their existing step costs. The default ten-step
budget may need explicit enlargement for longer iterative missions. Retries share
the existing mission retry allowance rather than resetting it each round.
Tool attempts are charged before execution, including unknown tools and failures.
Exceptions from tools become sanitized failure results. Provider usage is added
for every returned response, including subsequently rejected output. Failed calls
without usage metadata cannot be assigned invented token usage.

Checks precede provider requests (including retries) and tool attempts. They do
not interrupt synchronous execution, reserve output tokens, or guarantee a hard
wall-clock/token ceiling. A returned response may overshoot the token budget;
unknown usage cannot enforce it. Existing adapters govern request timeouts.
Elapsed runtime accumulates across orderly runs; downtime and uncheckpointed
runtime lost to abrupt process death are not measured. Semantic verification is
unchanged and is not included in provider token accounting. Conversation capacity
is bounded by the existing 32-message request contract; exhaustion is controlled.
Budget exhaustion returns a partial report retaining evidence and diagnostics,
without publishing unverified candidate findings.

## Checkpoints and recovery

The optional `execution` checkpoint addition defaults to absent for old files.
It stores the policy round cap, rounds started, typed conversation, remaining
batch calls, final response and an in-flight marker. A completed tool's result,
evidence, conversation entry and cursor are saved together atomically. Resume
continues remaining calls without replaying those durable results; checkpoint
policy takes precedence over a newly constructed service's defaults.

Before external execution, an in-flight marker and tool attempt charge (or round
charge) are persisted. An interrupted provider or tool operation with that marker
is ambiguous: resume fails closed with a partial report, not automatic replay.
This deliberately sacrifices availability rather than guessing whether execution
completed. There is no exactly-once guarantee across arbitrary crashes, no
multi-process locking, and no new automatic recovery of RUNNING missions;
existing interruption/resume controls still apply. Legacy checkpoints have no
conversation cursor and retain historical restart behavior. Retained findings
continue through both structural and semantic revalidation.

No analytics/PatchCore integration, live inference, cloud operations, dataset
changes or frozen evaluation report updates are included.
