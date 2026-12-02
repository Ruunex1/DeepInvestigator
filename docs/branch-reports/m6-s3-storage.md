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
`deepinvestigator-dev-83921/documents/manuals/`. AWS CLI authentication through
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

## Remaining work

The read-only S3 path is verified for the current authenticated session. The
temporary credentials can expire, so a later deployment still needs an
appropriate least-privilege runtime role. No IAM policy, bucket policy, or AWS
infrastructure was created or changed.
