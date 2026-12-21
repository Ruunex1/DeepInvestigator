# Development and experimental setup guide

This guide preserves the detailed local setup, API, model, dataset, evaluation,
and deployment notes previously in the project README. It is a historical
technical reference: sections describe different opt-in configurations and
evaluation stages, not one fresh-clone demonstration. For the supported
lightweight entry point and current validation boundaries, start with the
[portfolio README](../README.md).

## Prerequisites

- [uv](https://docs.astral.sh/uv/)
- Python 3.12 (uv can provision a compatible runtime when necessary)

## Local API setup

For the validated deterministic Mock mission, follow the
[portfolio demonstration guide](demo.md). The commands below start the
development API as a separate path; they are not the M7.4 demo commands.

```powershell
uv sync --all-groups
uv run uvicorn deepinvestigator.api.app:app --reload
```

## Fictional factory analytics (R6d, opt-in)

The structured factory dataset is generated locally and ignored by Git. With
the three fictional manuals present under `data/corpus/`, reproduce it in a
*new* output directory and validate it:

```powershell
uv run python scripts/generate_factory.py --output data/synthetic/factory-operational-v1
uv run python scripts/validate_factory.py --input data/synthetic/factory-operational-v1
uv run python evals/run_structured_analytics.py
```

Generation refuses overwrite. The evaluation uses independent CSV references
and an isolated registry; it does not invoke an LLM or add analytics tools to
the default mission. See the [architecture note](./architecture/structured-factory-dataset.md)
and [R6d branch report](./branch-reports/m5-r6d-structured-analytics.md).

### Windows: `uv` is not recognized

The `uv` installer adds itself to `PATH`, but PowerShell terminals already open
at installation time do not receive that update. Close the terminal and open a
new one, then run the commands above.

To run the demo immediately without restarting your terminal, use the installed
executable directly:

```powershell
& "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe\uv.exe" run python scripts/demo_m1.py
```

Open <http://127.0.0.1:8000/health>. It should return:

```json
{"status":"ok"}
```

Interactive API documentation is available at <http://127.0.0.1:8000/docs>.

## M1 local demo

M1 defaults to a deterministic mock provider, so it has no credentials,
downloaded model, or network requirement. It submits a mission, performs the
allow-listed `echo_objective` tool call, and returns a structured report:

```powershell
uv run python scripts/demo_m1.py
```

To use a locally running Ollama model, construct `MissionService` with
`OllamaProvider`. The adapter uses Ollama's documented `POST /api/chat`
endpoint with `stream: false`; it is intentionally not the default because it
would make ordinary tests depend on a local service and installed model.

## M2 retrieval demo

Start the API, upload a text PDF at `POST /v1/documents`, then query
`GET /v1/documents/search?query=pressure+limit`. Each result includes its
evidence ID, source filename, page number, and similarity score.

Run the synthetic, versioned retrieval benchmark with:

```powershell
uv run python scripts/run_retrieval_benchmark.py
```

## Real visual-data preparation (MVTec AD)

Real industrial visual evidence is prepared locally and is never downloaded by
tests. MVTec AD is licensed under CC BY-NC-SA 4.0; review the terms, attribution,
and non-commercial restriction in the [data card](./data_card.md) before use.
Obtain the archive manually through MVTec's official download route, extract it
outside Git, then run the following command with `--dataset-root` pointing at the
directory that directly contains `bottle/`, `cable/`, and `metal_nut/`:

```powershell
uv run python scripts/prepare_mvtec_manifest.py `
  --dataset-root data/raw/mvtec_ad `
  --accept-license
```

This writes the ignored restricted provenance file
`data/manifests/mvtec_ad_assets.private.json`. It contains original paths and
defect labels, so do not commit it or make it available to agent-facing tools.
The source registry is [sources.json](../data/manifests/sources.json).

## M3 bounded-workflow demo

`POST /v1/missions` now executes a bounded local workflow and stores an ignored
JSON checkpoint under `data/processed/checkpoints/`. Inspect a mission with
`GET /v1/missions/{id}`, retrieve its report with `GET /v1/missions/{id}/report`,
and resume an explicitly interrupted mission with
`POST /v1/missions/{id}/resume`. The default mock provider remains offline and
deterministic. Limits cover workflow steps, tool calls, tokens, and elapsed time;
budget exhaustion returns a partial report instead of silently continuing.

### Semantic verification in missions (M5-R3c)

Mission findings pass structural citation resolution and semantic verification
against **only their cited mission evidence**. Conservative Rules is the
offline default. Set `DEEPINVESTIGATOR_SEMANTIC_BACKEND=guarded-minilm-v2` to
opt in to experimental Guarded MiniLM V2; install the existing `semantic-nli`
extra and supply the pinned local snapshot at
`data/processed/model-cache/minilm-nli/b95119ce93d3e065de6214e38cd4a97b0f2f2c6d`
or set `DEEPINVESTIGATOR_SEMANTIC_SNAPSHOT` to that directory.
`DEEPINVESTIGATOR_SEMANTIC_THREADS` defaults to 4. The model loads once on
application construction, uses local files only, and never falls back to Rules.

Only supported findings appear in report conclusions. The summary is built
deterministically from accepted statements and citation IDs; provider summary
text is ignored. With no accepted findings it says verified evidence is
insufficient. Contradictions and semantic abstentions are disclosed separately
from verifier failures or unavailability in `limitations`. Report and API shapes
remain unchanged. Guarded MiniLM V2 is **experimental, not production-certified**:
the held-out provisional set showed residual unsafe acceptance (1/21) and low
supported recall (2/9). See the [R3c integration report](./branch-reports/m5-r3c-semantic-integration.md).

## M4 multimodal evidence baseline

Offline interchangeable detectors and the bounded CPU ResNet-18 PatchCore-style variant
are described in [the detector ADR](./adr/0016-bounded-cpu-patchcore.md).
The optional `vision` extra is locked but is not required by the default environment.
A real-backbone pilot and one frozen three-category MVTec campaign completed: PatchCore
macro image AUROC **0.984120**, AP **0.992405**, recall **0.898668**, F1 **0.937718**;
luminance AUROC **0.426664**. All 696 detector/image predictions completed without
operational failures, but PatchCore missed 25 Cable anomalies. PatchCore is the experimental
specialized CV candidate for R6e, not a production default. See the
[audited R6a closure](./branch-reports/m5-r6a-industrial-anomaly-detection.md) for pixel
approximation, provenance, resource scope and limitations. No production mission
integration, redistribution permission or cross-domain generalization is implied.

R6b closes the opt-in local SmolVLM2-500M experiment: 30/30 requests attempted,
23/30 accepted structured outputs, but zero anomaly recall on 12 decided anomalies
and pervasive prompt-example reproduction. Human semantic correctness was not evaluated.
PatchCore remains the selected experimental detector; VLM outputs must not be promoted
to trusted visual evidence. See the [aggregate closure](./branch-reports/m5-r6b-vlm-closure.md)
and [architecture decision](./architecture/visual-language-status.md). Defaults are unchanged.

M4 adds a controlled `analyze_image` tool. It accepts only an opaque MVTec asset
ID from the restricted local manifest, returns structured image-level evidence,
and writes its JSON artifact under ignored `data/processed/vision/`. It never
returns original paths, MVTec labels, or image bytes. The initial model is a
transparent luminance-distance baseline (`luminance-zscore-v1`): it records a
whole-image spatial reference but does **not** localize or diagnose defects.

Calibrate on the official `train/good` images and evaluate once on the official
test split for one locally acquired category:

```powershell
uv run python scripts/run_vision_baseline.py `
  --dataset-root data/raw/mvtec_ad `
  --category bottle `
  --accept-license
```

The command stores an ignored local report and artifacts. Its test labels remain
evaluation-only. Video support currently produces a deterministic sampling plan
with exact frame timestamps and an explicit warning that no claim covers
unsampled intervals; decoding footage is deliberately deferred until licensed
video data is in scope.

## M5 reproducible evaluation

Run the deterministic held-out baseline comparison:

```powershell
uv run python scripts/run_m5_evaluation.py
```

The default command refreshes the tracked baseline report. For exploratory or
regression reruns, preserve it by writing to an ignored output path instead:

```powershell
uv run python scripts/run_m5_evaluation.py `
  --output data/processed/m5_baseline_local.json
```

It evaluates four bounded baselines against eight held-out cases from the
versioned 24-mission set: a no-evidence mock, retrieval only, retrieval with a
claim, and retrieval with deterministic citation verification. The generated
machine-readable report is [m5_baseline_report.json](../evals/reports/m5_baseline_report.json);
read the scoring rules and limitations in
[m5_baseline_report.md](../evals/reports/m5_baseline_report.md). No external model,
network request, or paid inference is used.

### Actual mission workflow development baseline (M5-R1)

The separate [M5-R1 baseline](../evals/reports/mission_workflow_dev_v1_baseline.json)
measures the real mission service with deterministic scripted providers. It
distinguishes the default app registry from evaluation-only fixture and real
retrieval adapters; it does not measure live-model reasoning. Run it into a
fresh ignored directory:

```powershell
uv run python scripts/run_mission_workflow_evaluation.py --output-dir data/processed/mission-workflow-run-01
```

See the [M5-R1 report](./branch-reports/m5-r1-mission-evaluation.md) for
the frozen results, provenance, explicit baseline-publication procedure and
limitations. M5 as a whole remains in progress.

### Mission document search (M5-R2a)

The default mission registry now exposes read-only `search_documents` alongside
`echo_objective`. The tool and document endpoints share the same in-memory index;
upload a text PDF through `POST /v1/documents` before a model requests search.
The default mock continues to call echo rather than choose search. At M5-R2a,
search results were passed to the provider as untrusted tool data but were not
yet propagated into mission evidence or structured findings. See the
[M5-R2a report](./branch-reports/m5-r2a-retrieval-tool.md).

Mission document-search results can now be collected as structured evidence.
Each result batch is validated atomically; malformed or conflicting evidence
returns a sanitized tool failure without changing previously accepted evidence.
At M5-R2b, when a provider returned a JSON object with a `findings` array, the
workflow retained findings with nonempty citations resolving to mission evidence.
That structural-only behavior is superseded by M5-R3c semantic gating and
deterministic summaries below. See the historical
[M5-R2b report](./branch-reports/m5-r2b-evidence-findings.md).

### Native workflow development evaluation (M5-R2c)

The separate offline native protocol ingests deterministic PDFs and records
candidate and accepted findings independently. Its scorer independently checks
native results before application filtering. Run it into a fresh ignored
directory with `uv run python scripts/run_native_mission_workflow_evaluation.py
--output-dir data/processed/native-eval-01`. The historical M5-R1 baseline is
unchanged. See the [M5-R2c report](./branch-reports/m5-r2c-native-workflow-evaluation.md)
and [frozen native V2 baseline](../evals/reports/mission_native_workflow_dev_v2_baseline.json)
for scoring rules and limitations. The historical V1 benchmark remains separate;
structural citation validation does not establish semantic grounding or live-model
performance. At that stage M5 remained incomplete; its later evidence is
summarized in the [portfolio evaluation summary](evaluation-summary.md).

### Semantic grounding design (M5-R3a)

The provider-independent semantic-verification contract and 36-case synthetic
development dataset are specified in the
[M5-R3a report](./branch-reports/m5-r3a-semantic-grounding.md). They were
originally evaluated separately from mission execution.
Structural citation resolution remains distinct from semantic support. Conditional
semantic metrics are reported alongside coverage and end-to-end reliability so
operational failures cannot silently disappear from the denominator.

### Semantic rule baseline (M5-R3b.1)

The development-only rule baseline is described in the
[M5-R3b.1 report](./branch-reports/m5-r3b1-semantic-baseline.md). The
reviewed synthetic held-out dataset is frozen for experimental evaluation at
[`evals/datasets/semantic_grounding_heldout_reviewed_provisional_v1.json`](../evals/datasets/semantic_grounding_heldout_reviewed_provisional_v1.json);
see its [review report](../evals/reports/semantic_grounding_heldout_review_v1.md)
for the SHA-256, class distribution, case-ID mapping, and evaluation
restrictions. It is not a benchmark result: no held-out evaluation has been
performed.
To run the development set into a fresh ignored directory:

```powershell
uv run python scripts/run_semantic_development_evaluation.py --output-dir data/processed/semantic-dev-run
```

Those development measurements are not evidence of production-quality
semantic verification. The dataset is synthetic and public, has not received
independent human annotation review, and shares reasoning patterns with
development cases. Do not use it for tuning; use it only in a separately
specified held-out experiment. The existing dataset loader is development-only.

### Optional CPU MiniLM benchmark (M5-R3b.2b)

The rule verifier remains the default. For the opt-in development-only MiniLM
benchmark, use at least 4 GiB available RAM and 5 GiB free disk. Acquire only
the five pinned files shown below; runtime verifies their fingerprints and
loads locally with remote custom code disabled.

```powershell
uv sync --locked --extra semantic-nli
$revision = 'b95119ce93d3e065de6214e38cd4a97b0f2f2c6d'
$snapshot = "data/processed/model-cache/minilm-nli/$revision"
New-Item -ItemType Directory -Force $snapshot | Out-Null
foreach ($file in 'config.json','tokenizer.json','tokenizer_config.json','special_tokens_map.json','model.safetensors') {
    curl.exe --fail --location --output "$snapshot/$file" "https://huggingface.co/cross-encoder/nli-MiniLM2-L6-H768/resolve/$revision/$file"
    if ($LASTEXITCODE -ne 0) { throw "Download failed: $file" }
}
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:TOKENIZERS_PARALLELISM = 'false'
uv run --no-sync python scripts/run_semantic_development_evaluation.py --backend minilm --snapshot $snapshot --threads 4 --output-dir data/processed/minilm-dev-new
```

Independent evidence/claim pairs cannot establish conclusions requiring
multiple passages. The verifier abstains on qualifying conflict or an
over-limit pair, and scores are not calibrated confidence. The
[first-run report](./branch-reports/m5-r3b2b-minilm-nli.md) documents higher
development accuracy **and a new unsafe acceptance**; MiniLM is not a
production verifier or a held-out result. CI and the default image do not
select the neural extra.

### Optional CPU DeBERTa comparison (M5-R3b.3)

The second neural backend is an opt-in development experiment, not a mission
backend. Require at least 5 GiB available RAM and 5 GiB free disk before
acquisition or inference. The existing locked `semantic-nli` extra is sufficient:
the pinned fast tokenizer loads without SentencePiece. Download only these five
files from the immutable revision into the ignored snapshot, then run one fresh
process with offline loading:

```powershell
uv sync --locked --extra semantic-nli
$revision = '6c749ce3425cd33b46d187e45b92bbf96ee12ec7'
$snapshot = "data/processed/model-cache/deberta-nli/$revision"
New-Item -ItemType Directory -Force $snapshot | Out-Null
foreach ($file in 'config.json','tokenizer.json','tokenizer_config.json','special_tokens_map.json','model.safetensors') {
    curl.exe --fail --location --output "$snapshot/$file" "https://huggingface.co/cross-encoder/nli-deberta-v3-base/resolve/$revision/$file"
    if ($LASTEXITCODE -ne 0) { throw "Download failed: $file" }
}
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:TOKENIZERS_PARALLELISM = 'false'
uv run --no-sync python scripts/run_semantic_development_evaluation.py --backend deberta --snapshot $snapshot --threads 4 --output-dir data/processed/deberta-dev-new
```

The loader verifies revision-specific metadata blob IDs and the safetensors
SHA-256 before use. It enforces CPU FP32, fast tokenizer, architecture, label
mapping, 512-token pair limit and four threads; no fallback or truncation occurs.
The [comparison report](./branch-reports/m5-r3b3-deberta-nli.md) records the
first 36-case run: DeBERTa tied MiniLM at 27/36 correct and 1/24 unsafe
acceptances, with different errors. Rules remain the default. Neither neural
backend is calibrated or production-ready.

### Optional local Ollama semantic experiment (M5-R3b.4b)

The Ollama verifier is for development evaluation only. One user-initiated
36-case development run is documented in the [measured comparison](./branch-reports/m5-r3b4b2-ollama-semantic-dev.md):
22/36 correct, macro-F1 0.5981 and **6/24 unsafe acceptances**. It is not
promoted. Rules remains the mission default; Ollama is not selectable as a
mission semantic backend.
The opt-in CLI requires the locally installed
`llama3:instruct` digest
`365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1`,
Ollama `0.12.10`, an unloaded model, and at least 8 GiB available physical RAM.
It never pulls a missing model. Any subsequent run requires a fresh ignored
output directory and a separately approved protocol:

```powershell
uv run --no-sync python scripts/run_semantic_development_evaluation.py --backend ollama --threads 4 --output-dir data/processed/m5-r3b4-ollama-dev-new
```

The completed dev-01 run used `data/processed/m5-r3b4-ollama-dev-01/`; the
command above is only a template for an approved new run. The fixed request
uses CPU-only generation, temperature 0, seed 42, a 2048-token
context, at most 128 output tokens, and a 5-minute keep-alive. The prompt and
settings are documented in the [offline implementation report](./branch-reports/m5-r3b4b1-ollama-semantic-offline.md).
The preflight context check is a conservative UTF-8 byte estimate with a
chat-template reserve, **not an exact token count**; Ollama is also instructed
to reject overflow instead of truncating or shifting. JSON Schema and prompt
instructions do not guarantee semantic correctness or prompt-injection
resistance. The observed unsafe acceptances include unresolved conflicts,
unsupported causation and instruction-like evidence.

### Offline hybrid policy replay (M5-R3b.5a)

The [development-only comparison](./branch-reports/m5-r3b5a-hybrid-simulation.md)
predeclares six policies and replays saved Rules, MiniLM, DeBERTa and Ollama
predictions without loading a model. All hybrids retain at least MiniLM's 1/24
unsafe acceptance; H6 improves accuracy to 29/36 but requires all three neural
calls per case. Rules remain the default. To reproduce, pass the four existing
`mission_workflow.json` reports and a **fresh** ignored output directory to
`scripts/simulate_semantic_hybrids.py` (see `--help` for arguments); no held-out
data is used. Do not implement the tested ensembles; retain MiniLM only as the
experimental neural candidate, not as the production default.

### Evidence-safety development experiment (M5-R3b.5b)

A [predeclared design](./branch-reports/m5-r3b5b-a-evidence-safety-design.md)
and [paired development result](./branch-reports/m5-r3b5b-b-evidence-safety-dev.md)
compare unchanged MiniLM with an opt-in deterministic evidence guard. On the
original 36 cases, unsafe acceptance fell from 1/24 to 0/24; on the new
30-case synthetic challenge, from 2/20 to 0/20. All predeclared gates passed,
but the challenge is author-annotated and development-only. Guarded MiniLM is
only a candidate for later held-out evaluation; **Rules remain the default**.
The raw paired output stays under ignored `data/processed/`; no production
integration or comprehensive prompt-injection protection is claimed.

### Corrective V2 evidence-safety experiment (M5-R3b.5b-C2)

The evaluated V1 guard used evidence-only inspection despite the frozen design's
claim-aware requirement; its [historical result](./branch-reports/m5-r3b5b-b-evidence-safety-dev.md)
is preserved, not reclassified as protocol-compliant. A separate
[corrective protocol](./branch-reports/m5-r3b5b-c1-corrective-protocol.md)
predeclared V2's claim-aware quotation rule, role boundary, and strict
attribution. The [single V2 development run](./branch-reports/m5-r3b5b-c2-evidence-safety-v2-dev.md)
passed all functional and development gates: original unsafe acceptance
1/24 to 0/24 and challenge 2/20 to 0/20, with one supported challenge
judgment lost. V2 guarded MiniLM is only an **experimental candidate** for
a separately designed held-out evaluation. Rules remain the default; no
production integration or further development tuning is planned. Zero
observed unsafe acceptances do not establish comprehensive protection.

### Final semantic held-out evaluation (M5-R3b.6)

The final 30-case provisional evaluation is recorded in the
[M5-R3b.6 report](./branch-reports/m5-r3b6-semantic-heldout.md). Guarded
MiniLM V2 meets the frozen relative gates as an **experimental** R3c candidate,
but both neural arms have 1/21 unsafe acceptance. Rules remain the default;
R3c integrates V2 as an opt-in mission backend, without production promotion.

## PDF-backed manual benchmark

The synthetic M5 benchmark remains a regression suite. A separate benchmark
uses the local PDFs in ignored `data/corpus/` and validates their filenames,
hashes, page counts, and chunk counts against a reviewed manifest before each
run. Place `manual_A_rev2.pdf`, `manual_B_rev2.pdf`, and `manual_C_rev2.pdf` in
that folder, then run:

```powershell
uv run python scripts/run_pdf_benchmark.py
```

The runner rebuilds a fresh in-memory index on every execution; it does not
reuse an API index or cache. See
[pdf_manuals_v1_report.md](../evals/reports/pdf_manuals_v1_report.md) for the
actual held-out result and limitations.

### Optional semantic retrieval embeddings (M5-R4a)

`hashing-dense-v1` remains the default in local runs, CI, Docker, and AWS.
To opt in to `sentence-transformers/all-MiniLM-L6-v2`, install the existing
`semantic-nli` extra (CPU Torch and Transformers), download only the pinned
revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` into the ignored
`data/processed/model-cache/all-minilm-l6-v2/<revision>/` directory, and set:

```powershell
$env:DEEPINVESTIGATOR_EMBEDDING_BACKEND = "minilm-l6-v2"
$env:DEEPINVESTIGATOR_EMBEDDING_SNAPSHOT = "data/processed/model-cache/all-minilm-l6-v2/1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
uv run --no-sync uvicorn deepinvestigator.api.app:create_app --factory
```

One explicit public snapshot download command (never run at application startup):

```powershell
uv sync --locked --extra semantic-nli
uv run --no-sync python -c "from huggingface_hub import snapshot_download; snapshot_download('sentence-transformers/all-MiniLM-L6-v2', revision='1110a243fdf4706b3f48f1d95db1a4f5529b4d41', local_dir='data/processed/model-cache/all-minilm-l6-v2/1110a243fdf4706b3f48f1d95db1a4f5529b4d41', allow_patterns=['config.json','model.safetensors','tokenizer.json','tokenizer_config.json','special_tokens_map.json','vocab.txt','1_Pooling/config.json','modules.json','sentence_bert_config.json'])"
```

The loader verifies SHA-256 fingerprints, uses safetensors, CPU float32 and
four intra-op threads, and refuses missing or modified artifacts without a
hashing fallback. It records inputs truncated beyond 256 word pieces. The
same encoder serves upload/stored-PDF ingestion, search API, and mission
`search_documents`; changing backend or model revision requires **re-indexing**
all documents because vectors are not interchangeable. The index is currently
process-local and in-memory. MiniLM retrieval embeddings rank passages; they
are distinct from the optional NLI semantic verifier that evaluates claims.
Similarity scores are not calibrated confidence or safe-abstention scores.
See the [M5-R4a report](./branch-reports/m5-r4a-semantic-embeddings.md).

### BM25 and hybrid retrieval (M5-R4b)

`DEEPINVESTIGATOR_RETRIEVAL_MODE` selects `dense` (default), `sparse`, or
`hybrid`. This affects the same process-local index used by the search API and
mission `search_documents` tool. Sparse uses standard-library BM25 only and
does not load an embedding model, even if an embedding backend is configured.
Hybrid uses the selected embedding backend plus BM25; choose MiniLM explicitly
for MiniLM + BM25. Restart and re-ingest PDFs when switching modes.

```powershell
$env:DEEPINVESTIGATOR_RETRIEVAL_MODE = "sparse"
uv run --no-sync uvicorn deepinvestigator.api.app:create_app --factory
```

For hybrid with the pinned local MiniLM snapshot, set
`DEEPINVESTIGATOR_RETRIEVAL_MODE=hybrid` alongside the MiniLM settings above.
BM25 preserves technical identifiers and uses `k1=1.5`, `b=0.75`; hybrid
combines one-based dense/sparse ranks via equal-weight RRF (`k=60`, 20 candidates
per branch). Dense cosine, BM25 and fused RRF scores have different scales and
are **not calibrated confidence**. See the [M5-R4b report](./branch-reports/m5-r4b-hybrid-retrieval.md)
for the single PDF comparison and limitations.

### Local and optional S3 document storage

The document API uses local storage by default: PDF uploads continue to work as
before, and `GET /v1/documents/storage` lists PDFs under `data/corpus/`. To
ingest a listed stored PDF through the normal parser, use
`POST /v1/documents/storage/{document_key}`. The same content hash still creates
the document ID and evidence IDs, and retrieved passages now include a logical
source reference (`local://...` or `s3://...`) alongside filename and page number.

Set `DEEPINVESTIGATOR_DOCUMENT_STORAGE=s3` plus the non-secret S3 location
settings shown in [.env.example](../.env.example) to select S3 when starting the
API. Boto3 receives temporary credentials from its standard provider chain, so
an authenticated AWS CLI profile is sufficient; do not create permanent keys or
put credentials in `.env`.

The S3 adapter is read-only. It lists PDFs with pagination, checks object
existence, and reads one selected object only under the configured prefix. It
maps missing documents, access denial, and connection failures to explicit API
errors. It has no S3 upload, delete, bucket-policy, or bucket-creation code.

The PDF benchmark can also synchronize those PDFs into ignored `data/corpus/`
before rebuilding its fresh local index:

```powershell
uv run python scripts/run_pdf_benchmark.py `
  --s3-bucket "<existing-bucket-name>" `
  --s3-prefix documents/manuals/ `
  --s3-region eu-north-1
```

The AWS identity needs only `s3:ListBucket` scoped to the prefix and `s3:GetObject`
scoped to the matching objects. The bucket name is a command-line setting, not a
hard-coded production configuration.

An intentionally guarded read-only smoke test is available but is **not** part
of normal tests and must be invoked manually after you approve live AWS access:

```powershell
uv run python scripts/smoke_s3_documents.py `
  --bucket "<existing-bucket-name>" `
  --prefix documents/manuals/ `
  --region eu-north-1 `
  --confirm-live-aws
```

It lists the prefix, checks one object, and reads its bytes without printing its
content. It creates, uploads, deletes, or changes nothing in AWS.

### M6.3a Bedrock provider (offline validated)

The API remains offline by default with `DEEPINVESTIGATOR_LLM_PROVIDER=mock`.
Setting `DEEPINVESTIGATOR_LLM_PROVIDER=bedrock` selects the Amazon Bedrock
Converse adapter, using the non-secret region, model, and generation settings
in [.env.example](../.env.example). Boto3 resolves credentials through its
standard provider chain; never add access keys or session tokens to `.env`.

The adapter converts the existing typed messages and allow-listed tool schemas
to Converse messages and `toolConfig`. It preserves assistant tool-use IDs and
returns matching tool-result IDs, including multiple calls in one response.
`MissionService` remains responsible for budgets, controlled tool execution,
and retries. Botocore makes one HTTP attempt per provider call; only the
mission's configured retry budget retries explicitly classified transient
provider failures. Authorization and validation failures are not retried.

Mission state records the provider name, model ID, token usage, stop reason,
retry count, provider-reported inference latency, and measured request and
mission elapsed time. Incomplete, filtered, malformed, or token-truncated
responses become partial failed missions rather than successful reports.

M6.3a tests are offline and do not make an AWS request. M6.3b requires separate
approval. Once Bedrock access is available, run exactly one guarded smoke test:

```powershell
uv run python scripts/smoke_bedrock.py `
  --region eu-north-1 `
  --model-id openai.gpt-oss-120b-1:0 `
  --confirm-live-aws
```

The command may consume model tokens. Do not run it until authorization and
model availability have been confirmed and live validation is explicitly
approved.

## Terraform infrastructure

The [manual CD workflow](./branch-reports/m6-8c-cd-workflow.md) supports an
OIDC-only preflight and a bounded Mock/S3 smoke task. The operator reports a
successful end-to-end AWS deployment and cleanup; see the
[M6.8 closure report](./branch-reports/m6-8d-cicd-closure.md) for evidence
and limitations. Future deployments still require separate authorization.

The [Terraform configuration](../infra/terraform/README.md) manages the adopted
development infrastructure in protected local state. M6.7c produced a
zero-change refreshed plan; see the [adoption report](./branch-reports/m6-7c-terraform-adoption.md)
for scope and limitations. State-aware commands must use the explicit private
state path described in the Terraform guide.

The human operator reports that the [GitHub OIDC deployment role](./branch-reports/m6-8c-oidc-infrastructure.md)
was provisioned and its post-apply plan converged. The successful smoke run
validated GitHub OIDC role assumption and ECS authorization on the positive
path; exhaustive negative-path enforcement remains untested.

## M6.4a local container

With a running Linux-container Docker daemon, build and run the local image:

```powershell
docker build -t deepinvestigator:local .
docker run --name deepinvestigator-local -p 127.0.0.1:8000:8000 `
  --mount "type=bind,source=${PWD}/data/corpus,target=/app/data/corpus,readonly" `
  --mount "type=volume,source=deepinvestigator-checkpoints,target=/app/data/processed/checkpoints" `
  deepinvestigator:local
```

Create the local corpus directory first and place only permitted PDFs there.
The named volume must be writable by container UID 10001. A newly created
Docker volume is populated from the image directory; existing volumes or bind
mounts may need their permissions adjusted. Do not put credentials in the
build context or image. Runtime environment variables may select S3 or Bedrock,
and the AWS SDK uses its normal credential chain; the default run above uses
Mock and local storage and requires no AWS credentials.

In a second PowerShell terminal, check liveness and run a Mock mission:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
$mission = Invoke-RestMethod -Method Post http://127.0.0.1:8000/v1/missions `
  -ContentType 'application/json' `
  -Body (@{ objective = 'Inspect the conveyor belt.' } | ConvertTo-Json)
Invoke-RestMethod "http://127.0.0.1:8000/v1/missions/$($mission.mission_id)/report"
Invoke-RestMethod http://127.0.0.1:8000/v1/documents/storage
```

To ingest a listed PDF, use `POST /v1/documents/storage/{document_key}`; then
query `/v1/documents/search?query=temperature%20limit`. To inspect logs and
request graceful shutdown, run `docker logs deepinvestigator-local` and
`docker stop deepinvestigator-local`. Remove the stopped container only when
you no longer need it; the named checkpoint volume persists separately.

The image uses one worker because the retrieval index and application state
are process-local. Index contents disappear when the process restarts and are
not shared across ECS tasks. The checkpoint volume persists checkpoint files,
not the retrieval index. Local Docker volumes are not a distributed ECS storage
solution. The local image build and container smoke tests were validated with
Docker Desktop; see the [M6.4a report](./branch-reports/m6-4a-docker.md)
for observed results and deployment limitations.

The manually published private ECR image and Windows credential-helper
workaround are documented in the [M6.4b ECR report](./branch-reports/m6-4b-ecr.md).
The published tag is a label, not proof of a reproducible build from that commit.

Two manually run ECS Fargate smoke tests passed, including S3 ingestion and a
separate Mock mission. This is a development deployment, not a production-ready
service; Bedrock remains blocked and image source provenance is unverified. See
the [M6.5 Fargate report](./branch-reports/m6-5-ecs-fargate.md) for the
user-reported results, limitations, and shutdown procedure.

## Quality checks

The [CI workflow](../.github/workflows/ci.yml) runs independent Python, Docker
smoke-test and backend-free Terraform validation jobs on pushes and pull
requests. It uses Mock/local runtime settings and does not deploy or access
AWS. The user reports all three jobs passed on GitHub Actions; see
the [CI report](./branch-reports/m6-8b-ci-pipeline.md) for local results.
The [attributes file](../.gitattributes) sets LF for source and CI formats in
future checkouts; it does not rewrite files already present in a checkout.

### Offline application metrics

The standard-library offline aggregator summarizes structured event records;
it is not a CloudWatch exporter. Its 50-record synthetic fixture, usage,
denominator rules, and validation limitations are documented in the
[M6.6d report](./branch-reports/m6-6d-offline-metrics.md). The independently
checked oracle covers 178 of 707 output leaf paths, not the complete output.
The CloudWatch query catalog, whose individual queries remain unverified, is in the
[Logs Insights catalog](./branch-reports/m6-6d-logs-insights-catalog.md).

### Local structured application events

The API emits JSON application events to stdout after its normal lifespan
startup. `DEEPINVESTIGATOR_LOG_LEVEL` defaults to `INFO`, and
`DEEPINVESTIGATOR_ENVIRONMENT` defaults to `local`. Supply non-sensitive
request IDs only. For the offline production-app smoke test, run
`uv run pytest tests/unit/test_observability_runtime.py -q -p no:cacheprovider`.
See the [M6.6c report](./branch-reports/m6-6c-structured-logging.md) for
event semantics, tested privacy boundaries, and proposed CloudWatch queries.
The developer subsequently validated representative JSON events on Fargate;
see the [M6.6 closure report](./branch-reports/m6-6-cloudwatch-observability.md)
for the tested scope, blank-field discrepancy and remaining limitations.

```powershell
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

## Architecture decisions

The initial architecture is a local-first modular monolith. See
[ADR 0001](./adr/0001-modular-monolith-local-first.md) for the decision and
its trade-offs. The implementation roadmap is maintained in
[TASKS.md](../TASKS.md).

### Optional cross-encoder reranking

The API and mission document-search tool share the configured retrieval pipeline.
Dense (default hashing), BM25 sparse, and dense/BM25 RRF hybrid retrieval remain
independent of reranker selection. Set these environment variables in PowerShell:

```powershell
$env:DEEPINVESTIGATOR_RETRIEVAL_MODE="hybrid"
$env:DEEPINVESTIGATOR_EMBEDDING_BACKEND="minilm-l6-v2"
$env:DEEPINVESTIGATOR_RERANKER="minilm-ms-marco"
```

The existing `semantic-nli` optional extra supplies CPU Torch and Transformers;
no new dependency is required. Provision the pinned local snapshot explicitly;
startup never downloads it and fails if selected artifacts are absent or modified.
Use `DEEPINVESTIGATOR_RERANKER=none` (default) to disable reranking.
See the [R4c report](./branch-reports/m5-r4c-cross-encoder-reranking.md)
for fingerprints, model distinctions, benchmark results and limitations.

### Development system evaluation (M5-R5a)

The [system evaluation report](./branch-reports/m5-r5a-system-evaluation.md) documents
12 offline development missions through the real API, native retrieval and production Rules
verification. Deterministic scripted fixtures are not autonomous LLM reasoning.
Run `uv run python scripts/run_system_evaluation.py --output-dir data/processed/system-dev-new`.
Raw observations remain ignored; each run requires a fresh directory.

### Real generative evaluation (M5-R5b/R5c)

Completed as an **experimental evaluation**, not demonstrated functional investigation success.
Native Qwen tool calling and final-only structured output were validated. Search-only
investigation policy improved expected-page recall from 3/9 to 7/9 and candidate citation
coverage from 3/12 to 13/14; both eight-mission campaigns accepted **zero findings**.
Runtime/token consumption increased about 2.1x/2.0x. Functional metrics and independent
human annotation remain pending; accepted citation metrics are unavailable (0/0).
See the [protocol, comparative results and 14 claim-review proposals](./branch-reports/m5-r5b-real-llm-evaluation.md).
Raw local observations and model snapshots are not required by default offline tests.

### Multimodal scripted integration (M5-R6e)

Opt-in native document/analytics/PatchCore tools, bounded iteration, typed provenance
and deterministic numerical/visual verification are integrated. Defaults remain
unchanged. [Configuration](./architecture/multimodal-mission-composition.md),
[20-mission development evaluation](../evals/reports/multimodal_dev_v1.md) and
[closure audit](./branch-reports/m5-r6e-multimodal-closure.md).
All 20 expected controlled outcomes passed; two final runs reproduced exactly
excluding latency. This is scripted software integration, not real LLM reasoning.
Real analytics and PDF retrieval were exercised; detector outputs were simulated
except for one separately reported approved CPU PatchCore smoke. The later R7
campaign closed partially with zero functional completions; independent
annotation remains outstanding. See the [R7 final report](../evals/reports/real_multimodal_r7_final_partial.md).
