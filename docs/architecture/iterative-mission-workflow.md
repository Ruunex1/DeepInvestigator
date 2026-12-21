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

## As-built mission execution and verification

This diagram covers the current default and opt-in paths. The default Mock
provider normally calls `echo_objective` and produces no document evidence;
document, analytics and visual evidence require their respective native tools
and configuration. Solid arrows are normal control flow; dashed checkpoint
arrows show persistence points, not separate services.

```mermaid
flowchart TD
    Submit["POST mission: objective"] --> Create["Create mission and local JSON checkpoint"]
    Create --> Plan["Validate request; fixed plan"]
    Plan --> Budget["Check step, token, time and tool budgets"]
    Budget -->|available| Policy{"Execution policy"}
    Budget -->|exhausted| Partial["Partial report; no unverified findings"]

    Policy -->|default| Once["One tool-enabled selection completion"]
    Policy -->|opt-in iterative| Round["Bounded tool-enabled round"]
    Once -->|no tool calls| Final["Final model response"]
    Round -->|no tool calls| Final
    Once -->|tool calls| ToolBudget["Check and charge tool attempts"]
    Round -->|tool calls| ToolBudget
    ToolBudget -->|exhausted| Partial
    ToolBudget -->|available| Execute["Execute allow-listed typed tool"]
    Execute --> Collect["Collect native evidence IDs and provenance when supported"]
    Collect -->|default| Assess["Assess evidence; save stage"]
    Collect -->|iterative| Save["Persist result, evidence and cursor"]
    Assess --> NoTool["No-tool final completion"]
    Save --> Budget
    NoTool --> Final

    Final --> Parse["Parse candidate findings"]
    Parse -->|valid| Citation["Structural citation resolution"]
    Parse -->|malformed| Withheld["Withhold candidate; record limitation"]
    Citation -->|missing or unresolved| Withheld
    Citation -->|resolves| Route{"Claim modality"}
    Route -->|document| Semantic["Semantic check on cited excerpts"]
    Route -->|analytics or visual| Typed["Typed snapshot vs native evidence"]
    Semantic -->|supported| Accepted["Accepted finding"]
    Typed -->|supported, normalized observation| Accepted
    Semantic -->|contradicted or insufficient| Withheld
    Typed -->|contradicted, unsupported or invalid| Withheld
    Semantic -->|error or unavailable| Failure["Operational verifier failure; withhold"]
    Typed -->|error| Failure
    Accepted --> Report["Deterministic summary, evidence and limitations"]
    Withheld --> Report
    Failure --> Report
    Partial --> Report
    Report --> Persist["Persist mission and report checkpoint"]

    Round -.-> Marker["Iterative pre-call in-flight marker"]
    ToolBudget -.-> Marker
    Save -.-> Persist
```

If the default selection returns no tool calls, that response is reused for
finalization; after tool calls, it requests a no-tool completion. Optional
iteration appends tool results and can select another round until it finalizes
or hits a budget. A structured-finalization provider may spend a reserved
schema-only completion; it is not guaranteed to produce a valid finding.
Budget checks are cooperative and do not interrupt an in-flight call.
Pre-call markers and saved cursors prevent replay of already-persisted tool
results, but ambiguous in-flight work fails closed: the system does **not**
promise exactly-once execution or guaranteed recovery.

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

The original R6e.1 workflow change did not add analytics or PatchCore. Their
later opt-in native integration and deterministic claim checks are documented
in [multimodal composition](multimodal-mission-composition.md) and
[modality verification](modality-verification.md). This diagram describes the
current implementation; it does not imply live Bedrock validation.
