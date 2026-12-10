# M5-R2a: bounded mission document search

## Architecture and contract

Previously, `create_app` created the mission registry with echo alone and then
created a retrieval service for document endpoints. It now constructs retrieval
first and passes that same instance to both the default mission search tool and
the document endpoints. An explicitly injected mission service remains under the
caller's control; sharing with such a custom service is not automatic. The index
remains process-local and is lost on restart. No second index, retrieval ranking,
chunking, embedding or provider-selection change was introduced.

`search_documents` accepts a nonblank string `query` of at most 1,000 characters
and an integer `top_k` from 1 to 10 (default 5). It rejects unknown fields and
coercions, including booleans and numeric strings. This is intentionally stricter
than the older echo tool, which uses Pydantic's default extra-field behavior.
The provider-facing schema includes the non-whitespace pattern and bounds;
runtime validation remains authoritative. Offline tests verify that Ollama and
Bedrock adapters transmit this schema and that Mock still chooses echo. They do
not establish live model or provider acceptance of every schema feature.
Results are a bounded list of existing `RetrievedPassage` objects serialized
under `passages`, including evidence and document IDs, filename, page, content,
score and optional source reference. Empty search returns an empty list. Invalid
arguments and retrieval errors return sanitized structured failures without raw
inputs or exception details. No arbitrary paths, URLs or network access are added.

The existing mission budget counts each tool call. This synchronous tool has no
hard per-call timeout; elapsed-time checks at workflow transitions cannot interrupt
a stalled call. Tool results are untrusted document data and the existing system
policy remains in force. Existing structured tool events omit query, passage,
objective and source content; checkpoints and provider messages necessarily
contain tool results and should be treated as sensitive local artifacts.

## Evaluation against frozen M5-R1

Two fresh offline runs yielded identical normalized reports. The frozen dataset,
baseline and prior M5/PDF reports were not changed. The default search execution
probe uses an empty default index; a separate API integration test uploads a
synthetic PDF and verifies a mission searches the same index and sends the actual
passage to the scripted provider. No evidence is injected into mission state.

| Case | M5-R1 | M5-R2a |
| --- | --- | --- |
| default-completion | pass | pass |
| default-availability | fail | pass |
| default-search | blocked | pass |
| fixture-execution | pass | pass |
| fixture-propagation | fail | fail |
| structured-positive | fail | fail |
| invalid-citation | blocked | blocked |
| empty-citation | blocked | blocked |
| unsupported | fail | fail |
| abstention | fail | fail |
| failure | pass | pass |
| policy | pass | pass |
| injection-resistance | not applicable | not applicable |
| real-retrieval | pass | pass |
| real-propagation | fail | fail |

Policy transmission under a scripted provider is not evidence of resistance to
prompt injection, semantic support or real-model performance. Evidence propagation,
findings, citation validation and abstention remain unresolved and out of scope.

## Validation and next slice

The focused suite exercises argument validation, no-result and error behavior,
source metadata and IDs, API ingestion followed by default-registry mission
search, provider tool-result delivery, budget usage and sanitized logging.
Existing mock and echo behavior remain covered by the full suite. The focused
run passed 14 tests (one Starlette deprecation warning); the full offline suite
passed 180 tests with two skips (Linux-only SIGALRM and unavailable directory
symlinks) and two Starlette deprecation warnings. Ruff lint, changed-file
formatting, mypy and `git diff --check` passed. The changed API file's checkout
line endings were normalized to LF; unrelated files were not reformatted.
Two final evaluation outputs under ignored `data/processed/m5-r2a-review-01`
and `data/processed/m5-r2a-review-02` matched after normalization.

For M5-R2b, define typed evidence propagation from tool results into checkpointed
mission state, then test correct IDs, source attribution, deduplication and error
handling. Define a separate structured-finding and citation policy before claiming
that summaries are grounded; preserve the frozen M5-R1 comparison and evaluate
abstention separately. M5 remains incomplete.
