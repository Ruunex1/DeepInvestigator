# M6.2: S3 document storage integration

## Scope

This branch adds S3 as a read-only alternative to local PDF document storage.
It does not provision AWS infrastructure, create credentials, alter bucket
permissions, or change embedding, retrieval, or evaluation behavior.

## Architecture

`DocumentStorage` is a minimal provider-neutral contract with three operations:
list documents, check a document key, and read one selected document. The local
implementation remains the default. The S3 implementation is selected only when
`DEEPINVESTIGATOR_DOCUMENT_STORAGE=s3` and reads only PDFs below its configured
prefix.

The storage ingestion bridge passes the fetched bytes and source reference into
the pre-existing `RetrievalService.ingest_pdf` method. Its SHA-256 document ID,
chunk IDs, page numbers, and retrieval algorithm are unchanged. S3 citations
retain `s3://bucket/key`; local citations retain logical `local://key` references
without exposing absolute local paths.

## Security and error behavior

- Boto3 uses the standard AWS credential provider chain; no credentials are
  stored in the repository. Its `crt` extra is included so an AWS CLI `aws login`
  session can be consumed without permanent keys.
- The adapter contains no upload, delete, bucket-creation, or policy mutation.
- It rejects path traversal, non-PDF keys, invalid object sizes, and duplicate
  filenames during listing.
- Pagination, missing objects, access denial, and connection failures have
  explicit test coverage.
- The live smoke test requires `--confirm-live-aws` and is not part of pytest.

## Verification

- `uv run ruff check .` passed.
- Scoped `uv run ruff format --check` passed for all changed Python files.
- `uv run mypy src` passed for 33 source files.
- `uv run pytest -q` passed: 40 tests.
- The deterministic M5 regression completed with output written only to ignored
  `data/processed/m6_m5_validation.json`.
- Before live-validation approval, the smoke-test CLI help was checked without
  making an AWS or S3 request.

## Technical debt noted during verification

- FastAPI's test client emitted an upstream Starlette/httpx deprecation warning.
  The tests passed, but the dependency compatibility path should be reviewed in
  a future maintenance update rather than changed incidentally in this feature.
- Pytest could not write its cache in the managed validation workspace
  (`PytestCacheWarning: Permission denied`). Test collection and execution still
  completed successfully. Recheck this in a normal local checkout, where it is
  expected to be an environment permission issue rather than an S3 defect.

## Approved live validation (2026-12-02)

The user explicitly authorized read-only access to
`<existing-bucket>/documents/manuals/`. AWS CLI authentication through
the temporary assumed role succeeded. No credential values, tokens, or AWS
account identifiers are recorded here.

- The S3 smoke test listed three PDFs and read `manual_A_rev2.pdf` (35,799 bytes).
- The observed keys were `manual_A_rev2.pdf`, `manual_B_rev2.pdf`, and
  `manual_C_rev2.pdf`.
- The S3 and local SHA-256 for `manual_A_rev2.pdf` matched:
  `714273f8d4cd661735b8ba4708669bad484fc55204584f1defd6ce6f439c2d24`.
- The S3-configured local API returned all three documents from
  `GET /v1/documents/storage` with S3 source references.
- `POST /v1/documents/storage/manual_A_rev2.pdf` returned document ID
  `714273f8d4cd661735b8ba47`, 14 chunks, and the expected S3 source reference.
- A `temperature limit` search returned evidence IDs and pages `p4`, `p5`, and
  `p2`. Each response contained the same S3 source reference.
- The same local PDF produced the identical document ID, chunk count, evidence
  IDs, and page references. Only the source-reference scheme differs by design.

The first live smoke attempt failed before reaching S3 because boto3 could not
consume the AWS CLI `aws login` credential provider without the CRT extra.
Adding `boto3[crt]` installed `awscrt`; the repeated smoke test then passed.
The temporary API used for validation was stopped afterward.

The bucket identifier previously appeared in tracked examples, tests, and
documentation. Current examples and tests use fictional values; the historical
identifier remains accessible in existing Git history. It is infrastructure
metadata, not a credential. A targeted pattern-based security scan cannot
prove that every secret or identifier has been found, particularly in binary
files or uncommon formats. Git history and agent checkpoint refs were not
rewritten.

## Remaining work

The read-only S3 path is verified for the current authenticated session. The
temporary credentials can expire, so a later deployment still needs an
appropriate least-privilege runtime role. No IAM policy, bucket policy, or AWS
infrastructure was created or changed.

## M6.3a: Bedrock provider offline implementation

M6.3a adds a `BedrockProvider` behind the existing provider-neutral LLM port;
it does not add a second agent workflow. The adapter uses Boto3's standard
credential provider chain and the Bedrock Runtime `Converse` API, but all M6.3a
validation uses injected fake clients and makes no AWS request.

The provider translates typed system, user, assistant, and tool-result messages
into Converse content blocks. It preserves assistant `toolUse` IDs, groups the
corresponding `toolResult` blocks into the following user turn, and supports
multiple tool calls in one assistant response. Unknown tool names still reach
the existing allow-list as controlled tool failures; malformed tool IDs, names,
or arguments are rejected before execution.

Provider responses now carry provider/model identity, stop reason, token usage,
Bedrock-reported inference latency, and locally measured request latency.
Mission state separately records aggregate provider latency, retry attempts,
and end-to-end application elapsed time. A `max_tokens`, filtered, guardrail,
malformed, or context-window stop reason cannot produce a completed report.

Retry ownership is intentionally singular: Botocore is configured for one HTTP
attempt, `BedrockProvider` classifies errors, and `MissionService` consumes the
existing bounded mission retry budget only for transient failures. Authorization
and validation failures are permanent and are not retried. The provider never
falls back to Mock.

M6.3b remains unverified. Its guarded smoke script must not be run until the
AWS authorization issue is resolved and the user explicitly approves one live
inference request.

### M6.3a verification

- Offline Bedrock adapter, MissionService, Mock, and Ollama regression tests
  passed (18 focused tests).
- The complete local pytest suite passed (51 tests).
- Ruff lint and mypy passed.
- The deterministic M5 runner completed successfully. It refreshed only its
  timing output; no benchmark definitions or provider baselines were changed
  as part of M6.3a.
- Repository-wide `ruff format --check .` still reports pre-existing formatting
  drift outside M6.3a files. M6.3a files pass the scoped format check.
- No Bedrock Runtime request was sent during implementation or validation.

### Evaluation-output incident and prevention

The M5 runner's default output path is the tracked baseline report. During
M6.3a validation it overwrote an already uncommitted local timing update. The
exact prior values were not recoverable from Git after the overwrite; this is a
workflow error, not a benchmark-result claim. Future exploratory or regression
runs must pass `--output data/processed/m5_baseline_local.json` (or another
ignored `data/processed/` filename). Only intentionally reviewed baseline
updates should write to `evals/reports/m5_baseline_report.json`.
