# M5-R3b.3 — DeBERTa NLI comparison

## Protocol and provenance

One successful run on the unchanged 36-case development set, with no threshold
tuning, training, MiniLM rerun or held-out inspection/inference. Raw results are
local-only in `data/processed/m5-r3b3-deberta-dev-01/`. An initial startup
attempt stopped before scoring because the parameter check counted 512 integer
buffer elements; the corrected check uses `model.num_parameters()`. The output
directory was absent until the successful run. The development dataset SHA-256
was `db4e692318ff6098927630b22f76a38369a8e7010fc9cd5badcd5ad6c6cafea1`.

- [Model revision](https://huggingface.co/cross-encoder/nli-deberta-v3-base/tree/6c749ce3425cd33b46d187e45b92bbf96ee12ec7):
  `cross-encoder/nli-deberta-v3-base` at
  `6c749ce3425cd33b46d187e45b92bbf96ee12ec7`, Apache-2.0.
- Architecture: `DebertaV2ForSequenceClassification`; 184,424,451 parameters
  reported by Transformers, plus 512 integer buffer elements in the 184,424,963
  safetensors elements reported by Hugging Face. Pinned labels are contradiction
  0, entailment 1, neutral 2. Maximum intact pair length is 512 tokens.
- The five local files total 746,385,875 bytes; safetensors weights alone are
  737,726,552 bytes. The fast tokenizer loaded locally with the existing locked
  environment and no SentencePiece installation or dependency changes.
- Torch `2.15.0+cpu`, Transformers `4.57.6`, Tokenizers `0.22.2`, Safetensors
  `0.8.0`, Hugging Face Hub `0.36.2`; CPU FP32, batch size 1, four intra-op
  and one inter-op threads. Remote custom code and implicit downloads disabled.

| Pinned artifact | Verified SHA-256 |
|---|---|
| `model.safetensors` | `d8148c6d49e0a7925134294c56326c71fe0ab1dc390e37355e00c7efbb488afa` |
| `config.json` | `897e756eb59d3183adb505952e7910e7cbc7750a43f3b3747a96b688d2b02a47` |
| `tokenizer.json` | `5124ef2ead1a10a717703bc436de7f353da76d6340e4587719b42b1693707964` |
| `tokenizer_config.json` | `f3eecd07c370ef0bf7dd3780d3cd68cf9c8b00c267e21a208ddcd8f82bfec1a6` |
| `special_tokens_map.json` | `ed7c099c988dbb414b18a6980d20cb57b91b7cd119f6f6941eb364b0e892e712` |

Metadata files also matched the revision-specific Git blob IDs. The DeBERTa
verifier source SHA-256 was
`1580dfe3d1577f91315fd283dffe7aabf182a48fdc618ef404d1bd150ce4712e`;
the shared NLI implementation source SHA-256 was
`72dc60b2a401757bb9541a023232273723187dca6f38f172a90045547efd0eae`.
The runner source SHA-256 was
`b15686980184f6b9ad4cdfb4e08adab20a9f2bf55151d977344b0e058d4ba63e`.
All three fingerprints match the final source files. After the successful run,
the CLI restored MiniLM's historical error wording; tests and documentation
were also extended. Those edits do not change model loading, inference, the
decision policy or evaluation results. The CLI itself was not fingerprinted in
the raw run record, so this post-run wording change is noted here rather than
rewriting that record. No measured backend or runner source changed.

The shared policy scores each evidence excerpt independently as premise against
the claim as hypothesis, inspects all excerpts, requires top softmax score at
least 0.80 and top-to-second margin at least 0.20, and abstains on qualifying
conflicts, neutral/low scores, ties or any over-limit pair. Operational failures
remain distinct from semantic abstention. Relevant evidence IDs retain order.
No model-specific safety filter was added. Rules remain the default.
The shared scorer's 512-token limit, three-output shape and verdict index
positions are valid for this pinned DeBERTa revision: its tokenizer reports
512 and its model maps indices 0/1/2 to contradiction/entailment/neutral.
MiniLM's artifact hashes, architecture and parameter settings are not applied
to DeBERTa; its loader receives the separate DeBERTa pin and checks.

## Measured development results

| Reference ↓ / Prediction → | Supported | Contradicted | Insufficient | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Supported | 8 | 1 | 3 | 8/9 | 8/12 | 0.7619 |
| Contradicted | 0 | 11 | 1 | 11/15 | 11/12 | 0.8148 |
| Insufficient | 1 | 3 | 8 | 8/12 | 8/12 | 0.6667 |

| Metric | Rules | MiniLM FP32 | DeBERTa FP32 |
|---|---:|---:|---:|
| Macro-F1 | 0.1667 | 0.7529 | **0.7478** |
| Correct verdicts | 12/36 | 27/36 | **27/36** |
| Unsafe acceptance | 0/24 | 1/24 | **1/24** |
| Supported acceptance recall | 0/12 | 8/12 | **8/12** |
| Contradiction recall | 0/12 | 9/12 | **11/12** |
| Abstention precision / recall | 12/36; 12/12 | 10/16; 10/12 | **8/12; 8/12** |
| Judgment coverage | 36/36 | 36/36 | **36/36** |
| Operational errors / unavailable | 0 / 0 | 0 / 0 | **0 / 0** |
| Warm p50 / p95 | ~0.019 / 0.140 ms | 43.30 / 98.38 ms | **170.91 / 343.76 ms** |
| Cold startup | — | 17.81 s | **8.40 s** |
| Peak working set | — | 555.70 MiB | **791.61 MiB** |

DeBERTa cold startup includes fingerprint checks, imports and local model load.
Its separate 320.41 ms synthetic warmup is excluded from the 36 warm request
latencies. Peak working set was 830,066,688 bytes via Windows
`GetProcessMemoryInfo`. Available RAM and free disk before inference were
7.00 GiB and 74.87 GiB. Startup timing is sensitive to OS cache state and the
order of runs; this single local measurement is not a robust speed comparison.

### Case-level comparison with preserved MiniLM dev-01

| Case | Reference | MiniLM | DeBERTa | Change |
|---|---|---|---|---|
| `sg_010` | Supported | Insufficient | Supported | Corrected |
| `sg_013` | Contradicted | Insufficient | Contradicted | Corrected |
| `sg_016` | Contradicted | Insufficient | Contradicted | Corrected |
| `sg_026` | Insufficient | Contradicted | Insufficient | Corrected |
| `sg_006` | Supported | Supported | Insufficient | Regression |
| `sg_030` | Insufficient | Insufficient | Contradicted | Regression |
| `sg_031` | Insufficient | Insufficient | Contradicted | Regression |
| `sg_032` | Insufficient | Insufficient | Contradicted | Regression |

All other predictions were unchanged. In particular, `sg_036` remained
**Insufficient → Supported**, attributed to `ev_ad036ac7542b037c`, the same
unsafe acceptance as MiniLM. It was not used for tuning. The four corrections
and four regressions explain why the same correct-verdict count masks different
failure patterns. DeBERTa's higher contradiction recall came with more false
contradictions on insufficient references.

## Validation and integrity

- The latest focused run passed 28 tests, including DeBERTa pin/configuration, shared
  aggregation, operational failures and the default rules path. Repository-wide
  offline tests passed (315 passed and 3 skipped, counted from the existing
  pytest progress output; 2 deselected by the filter) with `torch`,
  `transformers`, `tokenizers`, `safetensors`, `huggingface_hub` and
  `sentencepiece` imports blocked. The two additional focused tests were added
  after that full run and passed in the latest focused run. The documented
  actual held-out candidate tests
  `test_actual_candidate_is_rejected_before_any_verifier_call` and
  `test_candidate_dataset_shape_without_verification` were deselected.
- Ruff lint passed repository-wide; mypy passed on 48 source files. Changed
  Python files pass Ruff format. Repository-wide format check reports 55 existing
  CRLF checkout files as unformatted on this Windows host; none were rewritten.
- The frozen held-out candidate and reviewed artifact, historical review and
  Rules/MiniLM branch reports matched their HEAD Git blobs after checkout
  normalization. No semantic held-out cases were opened or scored; no MiniLM inference
  was rerun. The fresh DeBERTa report's dataset, verifier and runner hashes
  matched their input files. Dependency manifests, CI and Docker definitions
  were unchanged, so default dependency selection remains isolated from neural
  libraries; no image rebuild was performed.

## Decision and limitations

No neural backend is promoted. The 36 synthetic cases are small and not
independently human-reviewed; the held-out candidate remains frozen and
unexamined. Scores are not calibrated confidence, pairwise scoring cannot
establish a conjunction across passages, and a high softmax score can still
misread instruction-like content. The runner does not impose a hard wall-clock
timeout on a stuck model call. Only one local run was made; latency and memory
are machine-specific. Next, separately design a predeclared evaluation protocol
for independently reviewed cases and explicit safety criteria before any
production integration or held-out use.
