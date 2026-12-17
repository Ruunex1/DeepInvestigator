# R6b.4b.3 — recoverable output rejection, execution revision 2

Status: implemented/offline tested; new real benchmark **not executed**.
No prompt, model, schema, generation, matching-rule or dependency changes.

## Original-run audit

Inspected the summary and every record of ignored run
`e14ce9e605dd459f91d5c65ca15376c0`: 30 scheduled, 10 attempted, nine valid results,
one rejected result and 20 subsequent not-attempted records. Membership/order/content
hashes match the frozen sample. All original run and pilot files were hash-preserved.

Request 10 (opaque asset_000594) generated 90 tokens, not the 384-token cap; EOS is true.
Its retained text parses as JSON but lacks required appearance and limitations fields.
No timeout/resource violation is recorded. Strict rejection was correct.

Exact previous propagation:

1. Local adapter detects schema_validation_failed, retains safe diagnostics and raises
   VisualOperationError(invalid_output); it does not invent the missing fields.
2. Child worker sends a structured error reply and returns to its request loop.
3. Parent receive raises that error; describe's catch-all unconditionally terminates the
   child and closes IPC, setting cleaned=True.
4. Image service returns a failed ToolResult-like visual result, with no evidence content.
5. Benchmark sees the failure plus cleaned=True, clears ready and records the remaining
   20 assets as unavailable/not attempted. No further model calls occur.

This establishes an error-isolation defect, not an exhausted model/resource budget.
Actual child liveness at the original failure was not independently sampled afterward;
the code path and recorded outcomes explain the propagation.

## Descriptive example-reproduction audit (nine valid outputs only)

- 9/9 descriptions exactly equal the prompt example: "A round object is visible."
- 13/13 observation occurrences exactly equal "The object is round."
- 9/9 appearance values and limitation lists equal the example.
- Five responses equal the whole parsed example object. Four differ only by one additional
  identical observation, accounting for four excess duplicates / 13 observations.
- Thus the near-example cases contain repeated example text, not additional image-specific
  descriptions. Raw JSON formatting differs; canonical parsed comparisons ignore formatting
  only for this audit. Actual outputs are never deduplicated or repaired.

This is descriptive evidence of example reproduction/anchoring and weak specificity,
not independently verified visual correctness or proof that pixels were ignored. Existing
automatic metrics remain proxies; human semantic scoring remains not_evaluated.
The prompt intentionally remains unchanged.

## Correction and fail-closed boundary

[Worker](../../src/deepinvestigator/vision/vlm_worker.py) now marks only request-level
invalid_output after valid RGB request decoding/entry into inference as recoverable.
The parent consumes a complete bounded frame and validates its strict envelope and
request sequence ID. It checks worker liveness, monitored memory, deadline and absence
of buffered extra data/EOF before emitting an internal RecoverableOutputError.
The public error stays sanitized invalid_output; no raw text enters public errors/logs.

Only this internal signal bypasses termination. Invalid evidence is still rejected and
counted as a failure; the next independent asset may run on the same resident model.
There is no retry of the failed request, no repair, restart or fallback. Existing runner
continuation works because a healthy worker remains cleaned=False.

Other errors still terminate/join/close: timeouts, resource gates, crashes, malformed or
oversized frames, inconsistent envelopes, wrong sequence IDs, unexpected trailing bytes,
closed IPC, unmarked invalid_output and unexpected exceptions. A valid-looking error
code alone is insufficient to recover. Liveness may change after a check; the next IO
gate detects subsequent death and fails closed. Memory gates remain sampled, not OS caps.

## New freeze

Ignored package: `data/processed/vlm-benchmark-v2-auto-exec2/`.
[Public inventory](../../evals/datasets/visual_observations_v2_exec2.json) records parent
freeze, unchanged ordered sample/model configuration/matching rules and updated sources.

| Identity | SHA256 |
|---|---|
| New execution freeze | 4b39d02392a051e063a6295d8499188d89c9e7a6f9f86a81796b0095a3811978 |
| Parent freeze | d1c68a64c20cb122bd8906b9e3b1cd3676e9424033249295d6d69d496db84285 |
| Sample (unchanged) | f5176924b48e40331c6eb72d76a338d880ff518d94fca89b68deef5edbf9a9a9 |
| Model configuration (unchanged) | 786da3ee28d8b93bc2dbfe2408f2641fcc4d9800f10c439d055c23b3a7740f1b |
| Matching rules (unchanged) | 6f4c218282cdf86ff0ad8f02112abaefd2a79c8ec863d348c25527ff293c9225 |

The execution migration allows only the reviewed worker source change among protected
vision sources, refreshes evaluator/CLI source identities, and rejects matching-rule drift.
Original packages/runs/pilots are not edited. All 30 ordered assets, model configuration,
model-output schema, settings and resource limits were compared equal to the parent.
Private original-run audit includes exact artifact hashes and reproduction counts.

## Windows CMD — one fresh 30-image benchmark, not executed here

```cmd
REM Run from the repository root.
".venv\Scripts\python.exe" scripts\run_visual_observation_benchmark.py run --package "data\processed\vlm-benchmark-v2-auto-exec2" --automatic-only --snapshot "data\processed\vlm\pinned-flat" --dataset-root "data\raw\mvtec_ad"
```

Creates a fresh UUID run directory, loads one resident model and schedules the same 30
assets sequentially. Original 9/10 results are not merged into this new experiment.

## Validation

139 affected offline tests passed. Regressions include same-process valid/rejected/valid,
30 actual spawned-worker fake-model requests with 29 valid/one failure, fatal stop behavior,
and malformed/stale/inconsistent/unmarked/extra/closed IPC rejection. Ruff, five changed-file
format checks, mypy (75 source files), Git whitespace checks and final freeze verification
passed. Existing Starlette/httpx deprecation and LF/CRLF notices remain. All eight original
run/pilot files matched their initial hashes and membership. No real inference, model
download, installation, AWS operation, staging or commit occurred.
