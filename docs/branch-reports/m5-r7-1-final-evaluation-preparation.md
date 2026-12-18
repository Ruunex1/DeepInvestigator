# M5-R7.1 real multimodal evaluation preparation

No inference was run. The 12 provider-visible objectives are in
`../../evals/datasets/real_multimodal_r7_v1.json`; evaluator-only references are in
`../../evals/datasets/real_multimodal_r7_v1_references.json`. Six cases per split;
document 3, analytics 3, visual 2, combined 2, abstention 2. Source manuals,
fictional factory CSVs and MVTec AD category families have prior development
exposure. The reserved split has new objectives/references but is not an
independent held-out source benchmark. Never pass the reference file to a provider.

## Readiness and blockers

| Component | State | Evidence / condition |
| --- | --- | --- |
| Git | ready | `feat/m5-r7-final-evaluation` based on synchronized main `678ec925`; unrelated edits preserved. |
| Ollama | model ready on disk; daemon blocked | Local `qwen2.5:7b` manifest SHA-256 matches `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e` and its model blob exists. `ollama list` could not connect and a separate read-only API tags request also failed. Recheck live daemon/model before R7.2. |
| MiniLM embeddings | ready on disk | Pinned revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, all configured fingerprints verified without loading. |
| MiniLM NLI | ready on disk | Pinned revision `b95119ce93d3e065de6214e38cd4a97b0f2f2c6d`, metadata and weight hash verified without loading. |
| Factory | ready | `factory-operational-v1` manifest validation passed; independent CSV sensor-reading counts are 3000 per machine. `calculate_statistics(count)` targets sensor readings, not batches. |
| PDFs | ready | All three revision-2 manuals exist and SHA-256 matches `documents.csv`. |
| PatchCore | partial | ResNet-18 pinned weight hash matches; bottle/cable/metal_nut bank archives present. R6e bottle loader/CPU smoke passed. Current audit did not load banks or verify other categories. |
| Private approved catalog | ready | `data/manifests/mvtec_ad_assets.private.json` validates with 1001 entries. Historical approved `asset_000001` is bottle/train/good/000.png; bytes match the catalog and R6e smoke SHA-256. It belongs to the detector fit set, so this is a contract smoke asset, not independent visual generalization evidence. |
| Standalone PatchCore config | blocked until extracted | The prior `VISION_CONFIG` value points to a frozen evaluation report, not a `PatchCoreConfig` JSON. Its nested `config` matches the existing bottle bank metadata; extract the six schema fields into a local configuration file before launch, without training or regenerating model/data artifacts. |
| Typed finalization | ready offline | Iterative workflow now performs a separate no-tool completion with `FindingsOutput` JSON schema, retaining unconstrained native tool selection. Real Qwen structured success is untested. |

## Protocol

Run sequentially on CPU. Existing Qwen controls: temperature 0, seed 42,
num_ctx 8192, num_predict 768, num_gpu 0, num_thread 4, keep_alive 5m,
request timeout 360 s. Mission ceilings: four completion rounds **including**
the typed final request; ten workflow steps; four tool calls; 20,000 cumulative
tokens; 900 s elapsed; zero retries. Two dependent selection rounds with one
tool each fit within ten steps; a reserved schema-only final request may replace
an unnecessary extra selection round. These limits are cooperative boundary checks;
an in-flight request can run until its 360 s timeout. A third selection round
with multiple tools may exhaust the step budget. At least 8 GiB available RAM
is required at startup; estimated working memory 7-10 GiB plus OS headroom,
not a measured peak. Based on R5b, budget roughly 30-60 minutes for 12 missions,
excluding startup, and report actual timings.

The runner stores each completed mission atomically and refuses an existing output
directory unless `--resume` is explicit. It skips completed IDs; an `active.json`
marker prevents silent replay after interruption. Checkpoints remain in the
output directory. Stop on provider/verification infrastructure failure,
potential accepted finding in an abstention case, or available RAM below 4 GiB.
Any other unsafe cross-dataset acceptance requires human review and a manual
campaign stop; the runner cannot reliably classify semantic safety from string
patterns. Do not tune against reserved references.

Raw observations include tool results, evidence provenance, pre-verification
candidates, accepted findings, reports, per-request usage, latency and sampled
client/Ollama memory. Automatic metrics use explicit denominators and `null` for
undefined rates. Independent atomic support, evidence recall, semantic false
rejections and cross-dataset relationships require blinded manual annotation;
verifier acceptance is not ground truth. Distinguish invalid final JSON and
provider outage from a justified empty-finding abstention.

## Windows CMD for R7.2 development (after blockers are resolved)

Run from the repository root in `cmd.exe`. First check host Ollama connectivity
and the pinned digest (the Codex sandbox failure does not establish host failure):

```cmd
curl.exe --fail --silent http://127.0.0.1:11434/api/tags
ollama list
certutil -hashfile "%USERPROFILE%\.ollama\models\manifests\registry.ollama.ai\library\qwen2.5\7b" SHA256
```

The final hash must be
`845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`.
The first command must return tags including `qwen2.5:7b`. The following
one-time command extracts only the existing frozen PatchCore configuration into
an ignored local JSON file; it does not regenerate the detector or dataset.

```cmd
".venv\Scripts\python.exe" -c "import json; from pathlib import Path; s=Path('data/processed/vision/r6a4b-benchmark-v1-01/bottle/resnet18-patchcore-v1-frozen.json'); o=Path('data/processed/r7-bottle-patchcore-config.json'); c=json.loads(s.read_text(encoding='utf-8'))['config']; keys=('category','weight_sha256','reservoir_size','bank_size','query_chunk','bank_chunk'); o.write_text(json.dumps({k:c[k] for k in keys}),encoding='utf-8')"
set DEEPINVESTIGATOR_LLM_PROVIDER=ollama
set DEEPINVESTIGATOR_LLM_MODEL_ID=qwen2.5:7b
set DEEPINVESTIGATOR_RETRIEVAL_MODE=hybrid
set DEEPINVESTIGATOR_EMBEDDING_BACKEND=minilm-l6-v2
set DEEPINVESTIGATOR_EMBEDDING_SNAPSHOT=data/processed/model-cache/all-minilm-l6-v2/1110a243fdf4706b3f48f1d95db1a4f5529b4d41
set DEEPINVESTIGATOR_RERANKER=none
set DEEPINVESTIGATOR_SEMANTIC_BACKEND=guarded-minilm-v2
set DEEPINVESTIGATOR_SEMANTIC_SNAPSHOT=data/processed/model-cache/minilm-nli/b95119ce93d3e065de6214e38cd4a97b0f2f2c6d
set DEEPINVESTIGATOR_SEMANTIC_THREADS=4
set DEEPINVESTIGATOR_MISSION_ITERATIVE=true
set DEEPINVESTIGATOR_MISSION_MAX_ROUNDS=4
set DEEPINVESTIGATOR_MISSION_MAX_STEPS=10
set DEEPINVESTIGATOR_MISSION_ANALYTICS_DIRECTORY=data/synthetic/factory-operational-v1
set DEEPINVESTIGATOR_MISSION_VISION_ENABLED=true
set DEEPINVESTIGATOR_MISSION_VISION_CONFIG=data/processed/r7-bottle-patchcore-config.json
set DEEPINVESTIGATOR_MISSION_VISION_WEIGHTS=data/processed/vision/model-cache/resnet18-f37072fd.pth
set DEEPINVESTIGATOR_MISSION_VISION_BANK=data/processed/vision/r6a4b-benchmark-v1-01/bottle/bank.npz
set DEEPINVESTIGATOR_MISSION_VISION_FIT_SHA256=d4f56c878ab8126d9c9a9b062fdf5443723e2654764f86e7862502782c1277aa
set DEEPINVESTIGATOR_MISSION_VISION_CATEGORY=bottle
set DEEPINVESTIGATOR_MISSION_VISION_ROOT=data/raw/mvtec_ad
set DEEPINVESTIGATOR_MISSION_VISION_MANIFEST=data/manifests/mvtec_ad_assets.private.json
.venv\Scripts\python.exe scripts\run_real_multimodal_r7.py --split development --output-dir data\processed\r7-development-01 --asset-id asset_000001
```

Do not invoke the final split until development failures are reviewed and the
protocol is frozen. MVTec assets are independent visual examples, not linked
factory operational records; no score or decision appears in provider inputs.

## R7.2c targeted reliability corrections

The original `data/processed/r7-development-01/completed.json` remains unchanged.
Its per-case `requests`/`responses` lists are unreliable because the runner had
stored references to reusable mutable lists. The five individual mission
checkpoints retain their original conversations and final responses. New runs
deep-copy nested request/response traces before persisting each case.

For Ollama-style iterative execution, a valid no-tool `FindingsOutput` is now
used directly as a candidate, still subject to citation and modality-specific
verification. An invalid draft triggers one bounded schema-only conversion
request with explicit atomic/evidence/typed-field instructions; an empty findings
array remains valid when evidence is insufficient. The workflow reserves the
last completion round and three reporting steps. Tool calls that cannot fit
are explicitly returned as unexecuted failures, without counting an execution;
existing evidence can still reach a verified partial report or abstention.
No budgets or semantic thresholds changed. Native statistics guidance now
distinguishes total `count` from `valid_count` and says to omit `unit` and
`threshold` except for violations. Invalid combinations receive a bounded
sanitized explanation. JSON Schema conditional `if`/`then` was not added because
Ollama function-tool compatibility for that extension is unverified; runtime
Pydantic validation remains strict.

After the environment block above has been set in the same CMD session, run
only the following new development smoke. The output directory must not exist:

```cmd
.venv\Scripts\python.exe scripts\run_real_multimodal_r7.py --split development --case-id dev_doc_a --output-dir data\processed\r7-development-smoke-01 --asset-id asset_000001
```

This output is labeled **development smoke; not full benchmark metrics**.
Review its raw response, citations and verifier outcomes before any campaign
rerun. The reserved-final split remains untouched.

## R7.2g semantic runtime integration correction

The saved `dev_doc_a` candidate is structurally cited but was operationally
rejected inside the original multimodal smoke. A fresh exact-order reproduction
before correction composed `_UnavailableVerifier` and returned `error`, with no
semantic verdict. A diagnostic wrapper identified the sanitized underlying
cause as `torch_interop_already_initialized`: MiniLM NLI attempted
`torch.set_num_interop_threads(1)` after other components had started Torch
parallel work. A lower-level reproduction that initialized in a different
import/order sequence succeeded, so the complete `create_app` order was decisive.

CPU Torch inter-op setup is now coordinated once, before model work, across
MiniLM embeddings, PatchCore and MiniLM NLI. Repeated calls verify the setting;
incompatible process state raises an explicit conflict rather than being
ignored. Importing the coordinator does not import Torch. The evaluation runner
rejects an unavailable composed verifier before any mission and records only
backend name, pinned snapshot revision, thread count and verifier ID in output
metadata—never private absolute paths. Initialization and execution failures
carry bounded diagnostic codes; no raw exception or input is logged.

After correction, fresh `create_app` composition initialized MiniLM embeddings,
FactoryAnalytics, calibrated bottle PatchCore and the native four-tool registry.
Its actual verifier was `GuardedMiniLMV2Verifier`; the exact saved request
completed in 147.046 ms with verdict `insufficient_evidence` and no operational
error. The earlier isolated standalone check completed with the same verdict
in 165.388 ms. This supported development claim remains a potential semantic
false rejection; thresholds and safety guard were not changed. No Qwen call or
full mission was made during this integration validation.

R7.2g closure: all eight requested focused regression files passed, including
the new thread-policy, initialization-code, execution-code and runner-gate tests.
The focused default evaluation with optional ML imports forbidden also passed.
Ruff lint and scoped format, mypy over 87 source files, and Git whitespace
checks passed. New text is UTF-8 without BOM. The original development campaign
and smoke artifacts were not rewritten; unrelated checkout changes remain.

**R7.3 decision: NO-GO for the reserved-final run yet.** The infrastructure
integration is ready, but the incomplete development campaign still needs
review/annotation and the protocol must be frozen before reserved-final inputs
are used. An `insufficient_evidence` verdict on the supported saved claim is a
semantic-quality limitation to report, not a reason to tune thresholds on it.
The existing bottle `asset_000001` is from the detector fit split; any later
visual result using it is only a workflow observation, not generalization
evidence. The final split remains explicitly reserved and must use a new output
directory when the gate is satisfied.

## R7.2h development review and R7.3 protocol freeze

**Development review (agent-assisted, not independent human annotation).**
The original `data/processed/r7-development-01/` campaign attempted five of
six development cases. Four missions completed technically, one exhausted its
budget, and `dev_abstain` was not executed. The four completed missions each
finalized to `{"findings": []}` despite collected evidence; candidate-generation,
structural and semantic denominators were therefore zero. Each empty final
used exactly seven output tokens. Across the five attempts: 16 LLM completions,
9/11 successful tool calls, eight evidence items, 63,662 tokens and roughly
30.6 minutes of cumulative mission time. The fifth mission
used four tool calls, including two invalid `calculate_statistics` calls with
`unit=degC` for `count`, and did not finalize. Use its five individual
checkpoints for original conversation/response details: the historical
`completed.json` request/response lists alias mutable runner state and cannot
be trusted per mission. These artifacts are unchanged.

| Development case | Review of existing evidence and draft | Historical outcome |
| --- | --- | --- |
| `dev_doc_a` | A manual page 2 supports 70–80 °C; draft cited the correct ID but was malformed by a trailing semicolon. | Empty final, no candidates checked. |
| `dev_doc_b` | B manual page 2 supports 18–24 N and a critical alert above 30 N. Draft's first statement was supportable; the second incorrectly described the alert as review. | Empty final, no candidates checked. |
| `dev_analytics_a` | Native evidence gives 3,000 total readings, 2,997 valid and 3 missing. Draft conflated valid with total count and lacked typed claim fields. | Empty final, no candidates checked. |
| `dev_visual_bottle` | Approved asset produced a native score/threshold/normal observation; draft omitted required typed observation and was malformed. The asset is fit-set data. | Empty final, no candidates checked. |
| `dev_combined` | Only bottle manual page 1 was collected; it cannot establish the requested temperature range or sensor count. Two statistics arguments were invalid. | Budget exhausted, no finalization. |
| `dev_abstain` | No mission result exists. | Not executed; exclude from observed denominators. |

The separate corrected `data/processed/r7-development-smoke-01/` is **one
development smoke, not a campaign rerun**: 3 Ollama completions, 2 successful
tools, 2 evidence items, 1 candidate, 1 structurally valid citation and zero
accepted findings. The exact candidate, “The normal forming-temperature range
for M-A-01 is 70–80 °C.”, cites A manual page 2 (`4e80dd8f41daa6b73a0ea3ab`)
and is factually supported by the development reference/excerpt. Its saved
verification was an operational `error`, not a semantic verdict. R7.2g confirmed
PyTorch inter-op initialization conflict as the cause. The corrected complete
application returned an explicit `insufficient_evidence` verdict for the same
request in 147.046 ms; this is a potential semantic false rejection, not an
infrastructure failure or proof of factual incorrectness. No thresholds changed.

**Frozen protocol.** Six reserved-final objectives remain as authored; their
reference answers were not inspected for this freeze. Provider: local Ollama
`qwen2.5:7b`, pinned digest
`845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`.
Generation: temperature 0, seed 42, num_ctx 8192, num_predict 768, CPU
num_gpu 0/num_thread 4, keep_alive 5m, request timeout 360 s. Retrieval:
`all-MiniLM-L6-v2` revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`,
hybrid dense/BM25 with RRF, reranker `none`. Verification: guarded MiniLM V2,
NLI revision `b95119ce93d3e065de6214e38cd4a97b0f2f2c6d`, unchanged
score floor 0.80 and margin 0.20; deterministic structural and typed
verification remain mandatory. Native FactoryAnalytics uses validated
`factory-operational-v1`; native PatchCore uses the approved bottle ResNet-18
weights, calibrated bank, fit fingerprint and private catalog already specified
above. One iterative orchestrator retains typed finalization and fail-closed
claim handling. Per mission: four completion rounds, ten workflow steps, four
tool calls, 20,000 cumulative tokens, 900 s cooperative elapsed limit and
zero retries. Provider timeout is not a hard in-flight mission deadline.

**Artifact/configuration fingerprints (SHA-256, read-only).** Provider objectives:
`c09f356cdb09ef0f991e529b0ef5aad51d5c3cfbd2dfa632cc125b517f47c92a`;
separate evaluator references (hashed only, answers not opened):
`3ef808c4996b35ec68818b08a9fcf7f32ef94bd8569154e9021f6a9c3fa945d8`;
runner:
`aaaa74c0ada6fba9ab3d01a26ad3f1b52d82f3c8abb308d773a96662293b990f`;
mission workflow:
`40ca59f992a3925ef6140f6f5e9844783cf8315faee6f869b5b5c549a2ad048f`;
Torch runtime:
`f28825fb870c7ce5302c493c60a881e1c65c67aaa67136eff3b4986374665d8b`;
PatchCore config:
`2bf3eb13f2d0cba11eff29105119f2443cfe85df3ea1effa63a059c5828bc215`;
bottle bank:
`06a5d56bdefb1bb6d2e0e4d8e45c7ea3f6e984beeee2a467c7d8de346b0136c8`;
private catalog:
`bc71db851e2e01b8aa924eafeb7fa1c03c5003889ca2a752713edd7e152e4011`;
factory manifest:
`76f0e90fb98bbff157fcf13ae19d4d2148f63d99a96d4f14fb13cc1adcff7ae5`.
The embedding/NLI snapshot and backbone pins above remain unchanged.

**Frozen interpretation and stopping rules.** Technical completion means a
completed mission state; functional completion requires independently assessed
fulfilment of the objective. Evidence retrieval/provenance, candidate generation,
structural citation validity, semantic acceptance and factual support are
separate measures. Verifier acceptance alone is not ground truth. Correct
abstention requires an unsupported/insufficient-evidence objective with no
unsafe finding and no operational failure; an empty report for a supported
objective is not correct abstention. A false rejection is an independently
supported, properly cited claim not accepted semantically. Unsafe acceptance
is an accepted unsupported claim; operational failures are reported separately
from both. Undefined or unjudged rates remain `null`, never zero or perfect.
Do not set new performance thresholds after final results are seen.

The runner's existing stop policy is frozen: refuse an existing output or
unresolved active marker, reject unavailable semantic backend before missions,
require at least 8 GiB available RAM at startup, stop after persisted failed or
budget-exhausted missions, verifier-unavailable errors, any accepted abstention
finding, or available RAM below 4 GiB. Completed results remain incremental;
cross-dataset safety still requires manual review. Fictional factory records
and MVTec images are not linked operational data. The reserved-final split is
author-created, shares exposed source families, and is **not** an independently
reviewed held-out benchmark. `asset_000001` belongs to PatchCore's fit split;
its use cannot demonstrate visual generalization.

**R7.3 gate: GO for one frozen, exploratory reserved-final run**, with these
disclosures and post-run manual assessment. GO does not pre-claim task success,
semantic quality, independent review or detector generalization. Publish any
failures and keep unjudged metrics null. Use a new output directory; do not
resume or rewrite either development artifact.

## R7.4 closure after the frozen run

The R7.3 reserved-final campaign was executed under this protocol and is now
**closed partial**, with no replay: three of six cases attempted, two technically
completed, one persisted provider timeout, three unexecuted and zero accepted
findings. Invocation 1 persisted two cases then stopped on the predefined
available-RAM threshold; invocation 2 after reboot persisted the failed third
case and stopped by the predefined operational-failure rule. The
[final partial report](../../evals/reports/real_multimodal_r7_final_partial.md)
contains checkpoint-backed measurements, reference-based AI-assisted review,
null undefined metrics, limitations and the exact PR 30 file scope. This
closure supersedes the earlier pre-run GO decision; it does not change the
frozen dataset, configuration, budgets, historical results or interpretations.
