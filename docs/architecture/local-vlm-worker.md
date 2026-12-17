# R6b.3a: local adapter and resident worker (not live-validated)

## Verified checkpoint and native interface

Model: HuggingFaceTB/SmolVLM2-500M-Video-Instruct, Apache-2.0.
Immutable revision: `4cde9d208e19519c36917aa170fffc7e381aa0ad`.
[Official pinned metadata](https://huggingface.co/api/models/HuggingFaceTB/SmolVLM2-500M-Video-Instruct/revision/4cde9d208e19519c36917aa170fffc7e381aa0ad?blobs=true)
provides Git blob identities for configuration/tokenizer files and LFS SHA256 for weights.
The single FP32 model.safetensors is 2,029,990,624 bytes, SHA256
`b9bfd456c9472c0acd5719d6e514c4b859891af205ee1a736552fd3497b8b0c3`.
Other ONNX/quantized artifacts exist upstream but are not accepted by this adapter.

Required flat snapshot files (exact allowlist, all fingerprinted):

```text
added_tokens.json           chat_template.json
config.json                 generation_config.json
merges.txt                  model.safetensors
preprocessor_config.json    processor_config.json
special_tokens_map.json     tokenizer.json
tokenizer_config.json       vocab.json
```

Sizes and official identities are recorded in [local_vlm.py](../../src/deepinvestigator/vision/local_vlm.py).
Small files verify Git blob SHA1 (including Git's blob header); all files additionally
receive SHA256 for runtime provenance. This is not a fabricated publisher SHA256 claim
for the small files. Reject missing/extra files, symlinks, mutable revisions and alternate
weights. Treat the local directory as trusted read-only storage throughout loading to
avoid verification/load races; the service is not a sandbox against local filesystem writers.

[Pinned processor configuration](https://huggingface.co/HuggingFaceTB/SmolVLM2-500M-Video-Instruct/blob/4cde9d208e19519c36917aa170fffc7e381aa0ad/preprocessor_config.json)
defaults to 2048 longest edge, 512 crops and splitting enabled. We explicitly override
splitting off and image size to 512: the slow processor squares the image, losing aspect
ratio (documented pilot limitation), with exactly one crop and 64 image tokens.
The [pinned model config](https://huggingface.co/HuggingFaceTB/SmolVLM2-500M-Video-Instruct/blob/4cde9d208e19519c36917aa170fffc7e381aa0ad/config.json)
has image token 49190, patch size 16, scale factor 4, image size 512 and FP32 weights.

Transformers 4.57.6 native interfaces:
[SmolVLMForConditionalGeneration](https://github.com/huggingface/transformers/blob/v4.57.6/src/transformers/models/smolvlm/modeling_smolvlm.py),
[AutoProcessor/SmolVLMProcessor](https://github.com/huggingface/transformers/blob/v4.57.6/src/transformers/models/smolvlm/processing_smolvlm.py).
The processor explicitly requires num2words. Optional `vlm` uses the existing CPU
Torch/torchvision constraints, exact Transformers 4.57.6, and num2words 0.5.14.
Lock preparation added only num2words and its docopt dependency; no existing version changed.
No accelerate/device_map, FlashAttention, video decoder or quantization dependency.

## Adapter and IPC

The worker alone imports ML packages, verifies every snapshot file, loads native classes
with local_files_only=True, trust_remote_code=False and use_safetensors=True, then selects
CPU FP32, eval, inference_mode, SDPA, four Torch threads and one interop thread.
Greedy generation: batch one, no sampling, one beam, max 384 new tokens. Fixed versioned
prompt requests <=3 atomic observations, null spatial references and strict contract JSON.
Prompt maximum 2400 characters (chat template <=2800); actual input <=1536 tokens,
64 visual tokens, pixel tensor exactly [1,1,3,512,512], no padding/truncation.
Only newly generated tokens are decoded. Missing EOS, excessive length, invalid JSON,
duplicate keys, contract violations and nonnull regions fail without repair/retry.

[vlm_worker.py](../../src/deepinvestigator/vision/vlm_worker.py) implements the existing
VisualLanguageModel port using spawn, a single resident model and one nonblocking request
lock. Length-prefixed UTF-8 JSON uses validated request/reply contracts; RGB bytes travel
as bounded base64 without paths, labels, IDs or masks. Limits: four million source pixels,
16,001,024-byte request and 32,000-byte response. Receive lengths are checked before body
allocation. Socket IO uses bounded chunks and a shared absolute deadline; no pickle
deserialization for request/reply content. The spawn factory/configuration is trusted code.

Explicit start/close/context-manager lifecycle; startup, crash, inference error and timeout
all terminate/join the child and close IPC/process handles. No automatic restart, model
switch or fallback. Child-local offline environment flags complement local-only loading.
Use the context manager or finally/close, including on caller exceptions. Uncatchable parent
termination or OS failure is outside the cleanup guarantee; this is not a Windows Job Object.

Trusted application provenance records model revision, actual file hashes, fixed prompt,
processor files, generation settings and runtime-version manifest hashes. Existing service
adds asset content, decoding policy, schema and configuration identity. Runtime telemetry
is separate from model JSON. The caller must pass the worker's returned configuration,
not an independently invented identity; the pilot does this explicitly.

## Resource gates and telemetry

Default pilot gates: >=6 GiB available before starting; >=2 GiB available while active;
worker lifetime peak working set/RSS <=5 GiB. Separate 180-second startup and 120-second
inference deadlines. Parent samples memory around every 50 ms while waiting/transferring;
threshold breach kills the worker. **These are monitored termination gates, not OS-enforced
allocation limits**; transient spikes/system pressure may precede the next sample.
Parent JSON/base64 allocations are not counted as worker memory.
On hard termination, the latest sampled lifetime high-water mark may miss allocations
after the last sample; it must not be presented as an exact final peak.

[vlm_memory.py](../../src/deepinvestigator/vision/vlm_memory.py) uses Windows
GlobalMemoryStatusEx and GetProcessMemoryInfo (current and lifetime peak working set), or
Linux MemAvailable/VmRSS/VmHWM. Other systems fail closed. Memory query failure fails closed.
No psutil dependency. Resource values are conservative proposals, not measured feasibility.

## Subsequent operator commands (not executed here)

Install only after reviewing the dependency change:

```powershell
uv sync --locked --extra vlm
```

Acquire exactly the files above from the pinned revision into an otherwise empty directory.
This command deliberately downloads weights and is for a later explicitly authorized step:

```powershell
uv run --no-sync python -c "from huggingface_hub import snapshot_download; from deepinvestigator.vision.local_vlm import FILES, MODEL_ID, REVISION; snapshot_download(MODEL_ID, revision=REVISION, allow_patterns=list(FILES), local_dir='data/processed/vlm/snapshot')"
```

Hugging Face creates a `.cache` directory under local_dir. Copy only the twelve required
files to a separate flat, immutable pilot directory (do not delete or alter other caches):

```powershell
$vlmTarget = Join-Path (Get-Location) 'data/processed/vlm/pinned-flat'
New-Item -ItemType Directory -Path $vlmTarget -ErrorAction Stop
$vlmFiles = @('added_tokens.json','chat_template.json','config.json','generation_config.json','merges.txt','model.safetensors','preprocessor_config.json','processor_config.json','special_tokens_map.json','tokenizer.json','tokenizer_config.json','vocab.json')
foreach ($vlmFile in $vlmFiles) { Copy-Item -LiteralPath (Join-Path 'data/processed/vlm/snapshot' $vlmFile) -Destination $vlmTarget -ErrorAction Stop }
uv run --no-sync python -c "from deepinvestigator.vision.local_vlm import LocalVLMSettings, verify_snapshot; verify_snapshot(LocalVLMSettings(snapshot='data/processed/vlm/pinned-flat')); print('Snapshot verified')"
```

Pilot, substituting the actual approved local MVTec root and private manifest:

```powershell
uv run --no-sync python scripts/run_vlm_cpu_pilot.py --snapshot data/processed/vlm/pinned-flat --dataset-root '<local-mvtec-root>' --manifest '<private-asset-manifest.json>'
```

Entrypoint selects the lexicographically first Bottle training-normal manifest entry,
checks split/path/label evaluator-side and verifies content hash. No test assets. The
adapter receives only RGB pixels. One inference, not a benchmark, no prompt tuning.
Fresh UUID directory under ignored data/processed/vlm-pilots records exact identities,
available RAM, cold factory load and full startup duration, warm end-to-end duration
(decoding+IPC+preprocessing+generation+validation), token counts, structured validity,
operational outcome, lifetime peak memory/method and cleanup status. Warm means resident
model, not prewarmed kernels; one sample cannot establish latency distributions.

No package installation, weight acquisition or real inference was performed in R6b.3a.
Native checkpoint/runtime compatibility and resource/semantic suitability remain unverified.

## Offline validation

84 focused tests passed across local adapter/worker, visual contracts, legacy vision,
detector/PatchCore, health and mission modules. Spawned fixtures use no real ML model.
Repository Ruff, changed-file formatting, mypy (72 source files), offline lock consistency
and Git whitespace checks passed. One existing Starlette/httpx deprecation warning;
Git emitted existing LF/CRLF notices. Pilot --help only was executed, not the pilot.
Unrelated working-tree changes and historical artifacts were not edited.

## R6b.3b.3 targeted correction (2026-12-17)

Original ignored pilot `897b36bdc73948cd888829644dfe8f4c/result.json` is preserved:
SHA256 `75b025b64849dc9c2c8e061f4f856face943ac69563547e5f8d7246cdae14193`.
It records successful loading, 317 input/384 output/64 visual tokens, invalid_output
and successful cleanup. It retained neither raw output, terminal token nor validation
reason. Therefore limit exhaustion is established, but truncation, missing EOS and
JSON/schema failure cannot be distinguished retrospectively. Prompt verbosity or weak
JSON instruction following are hypotheses, not confirmed causes. The ignored splitting
argument is a verified configuration defect, not proof it caused the output failure:
the recorded tensor/token checks already passed before generation.

Installed Transformers 4.57.6 source confirms that SmolVLMProcessor's typed image kwargs
omit do_image_splitting; the underlying image processor supports its attribute. We set
`processor.image_processor.do_image_splitting = False` and remove the ignored call kwarg.
Loader now uses `dtype=torch.float32`, not deprecated torch_dtype. No dependency changes.
A local synthetic-image processor-only test (no model instantiated) verifies the rendered
pinned template, suffix `Assistant:`, one [1,1,3,512,512] tensor, exactly 64 visual tokens
and no ignored-argument warning. The checkpoint generation config and tokenizer both
identify EOS 49279 as `<end_of_utterance>`; explicit generation EOS/pad remain 49279/2.
Decoding still slices off every input token before decoding; no additional stopping
rules or forced EOS were introduced.

Prompt v2 replaces enum-placeholder pseudo-JSON with one schema-valid example and concise
instructions. The schema and status invariants are unchanged; there is no JSON repair.
Generation diagnostics independently record cap reached, terminal EOS, empty generation,
invalid JSON, schema failure, root status-invariant failure and preprocessing-contract
failure. At-cap output with EOS and valid JSON is accepted; cap exhaustion alone is not
treated as proof of truncation. Missing EOS remains invalid even if the JSON parses.

Default-configuration fingerprints:

- prompt SHA256: `19fdbc1b79360a5f42466d9deffb5b5c830a4d0a5e927f942d62d5afe2d8b0d0`
- generation SHA256: `5dd0e7b4878077202858c4984c1c3ebb6a08622967e3f329465c61af865c399e`

Generation identity now explicitly records processor-attribute routing and dtype loader
argument. Diagnostic retention does not change generation identity. Checkpoint, processor
file hashes, CPU FP32, four threads, batch one, greedy decoding, 384-token cap, memory and
deadline gates are unchanged. Manifest selection and image hash were checked against the
original pilot: same opaque asset_000001 and content, without inference.

Raw generated text is disabled by default. Only explicit `--local-diagnostics` enables
bounded (8000-character) retention in `diagnostics.private.json` inside the new ignored UUID
pilot directory. It travels separately from public errors, evidence and ordinary stats;
no production logging sink is introduced. Safe reason codes/EOS status remain in telemetry.
No second pilot has been executed by the agent.

Correction validation: 102 affected offline tests passed (including processor-only synthetic
preprocessing, never real model inference); repository Ruff, changed-file formatting,
mypy on 72 source files and Git whitespace checks passed. Existing Starlette/httpx
deprecation and LF/CRLF notices remain. Original artifact hash and new configuration
fingerprints were rechecked successfully.

Second pilot CMD command (creates a fresh UUID directory, never overwrites the original):

```cmd
REM Run from the repository root.
".venv\Scripts\python.exe" scripts\run_vlm_cpu_pilot.py --snapshot "data\processed\vlm\pinned-flat" --dataset-root "data\raw\mvtec_ad" --manifest "data\manifests\mvtec_ad_assets.private.json" --local-diagnostics
```
