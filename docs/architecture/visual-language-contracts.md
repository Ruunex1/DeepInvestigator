# R6b.2: isolated visual-language contracts

Implemented in [language.py](../../src/deepinvestigator/vision/language.py), with
[offline tests](../../tests/unit/test_vision_language.py). No model loading, dependency
changes, tool/API registration, video decoder or production-default changes.

## Candidate refinement (2026-12-17)

Official names include **Video-Instruct**; do not confuse these with SmolVLM image-only
checkpoints. Publisher cards and metadata were read without downloading weights.

| Candidate | Parameters | Official FP32 safetensors bytes | Repository revision |
|---|---:|---:|---|
| SmolVLM2-500M-Video-Instruct | 507,482,304 | 2,029,990,624 | 4cde9d208e19519c36917aa170fffc7e381aa0ad |
| SmolVLM2-256M-Video-Instruct | 256,484,928 | 1,025,998,224 | 9cda5c165b28c68a52e9bb542d2b89f0f6963709 |

Sources: [500M card](https://huggingface.co/HuggingFaceTB/SmolVLM2-500M-Video-Instruct),
[500M metadata](https://huggingface.co/api/models/HuggingFaceTB/SmolVLM2-500M-Video-Instruct?blobs=true),
[256M card](https://huggingface.co/HuggingFaceTB/SmolVLM2-256M-Video-Instruct),
[256M metadata](https://huggingface.co/api/models/HuggingFaceTB/SmolVLM2-256M-Video-Instruct?blobs=true).
Both advertise image/multi-image/video-to-text and Apache-2.0 licensing. Redistribution
must preserve applicable license/notices; model licensing does not override MVTec terms.

Recommend **500M** for the initial image-only CPU pilot. Raw FP32 parameters occupy
approximately 1.89 GiB versus 0.96 GiB for 256M. Planning estimates for bounded batch-one
process memory are 3-5 GiB and 2-3 GiB respectively, not measured peaks or guarantees.
Loading copies, visual tokens and generation can exceed these estimates. No claim of
industrial defect competence or acceptable CPU latency has been established.

Native SmolVLM support exists in the locked Transformers 4.57.6
[model implementation](https://github.com/huggingface/transformers/blob/v4.57.6/src/transformers/models/smolvlm/modeling_smolvlm.py).
Its [processor](https://github.com/huggingface/transformers/blob/v4.57.6/src/transformers/models/smolvlm/processing_smolvlm.py)
requires num2words. Python 3.12 and existing CPU Torch/torchvision are the intended runtime;
exact Windows checkpoint loading remains unverified. No upgrade or installation here.
Use CPU SDPA/eager rather than CUDA FlashAttention; video helpers are unnecessary for
the initial image pilot. 256M is a separately selected alternative; 2.2B is deferred.
Neither is an automatic fallback.

## Boundary and invariants

The service resolves an opaque ID through an authorized catalog, reads at most 20 MB,
checks a four-million-pixel cap before decoding, rejects multiframe input, and rebuilds
RGB pixels without filename, EXIF or other metadata. The adapter receives only those
pixels and the fixed task literal. No detector scores, masks or evaluator metadata enter
this path. Catalog selection/mission ownership remains the caller's responsibility.

Model JSON is strictly validated with extra fields forbidden, bounded strings, at most
eight observations/limitations, and qualitative uncertainty, never probability.
Each observation represents one claim; semantic atomicity/correctness is human-reviewed,
not something schema validation can prove.

- observed: nonblank description, at least one observation, determinate appearance,
  no abstention reason. Individual uncertain observations are permitted.
- partial: nonblank description, observations, reason for partial abstention and limitations;
  appearance may be indeterminate.
- abstained: empty description/observations, indeterminate appearance, reason and limitations.

Optional rectangles use normalized original-image coordinates with finite, positive size
and in-bounds extents. They are model predictions, not verified localization. An adapter
without grounding support must leave them null.

Application configuration is injected separately; model JSON cannot supply IDs, hashes
or provenance. Configuration includes pinned model/weight identities and hashes of
processor, prompt, generation and runtime manifests. Those manifests should retain actual
versions/settings in the later runner. Evidence identity covers opaque ID, exact source
bytes, configuration, decode bounds/policy, fixed task and output schema. It identifies
an input/configuration pair, not a unique stochastic execution or durable stored artifact.
No artifact persistence is introduced in this slice.

Operational failures are distinct from semantic abstention. Validation errors and raw
exception text never escape. Retryable defaults to false; no retries or fallbacks occur.
Byte/pixel/output limits are enforced here; hard inference deadlines and OS memory limits
are explicitly deferred to the R6b.3 worker. Default imports require only existing core
dependencies, and tests block optional ML imports in a fresh subprocess.

## R6b.3 next gate

Add an opt-in local-only 500M adapter and subprocess timeout/resource supervisor; separately
authorize dependency installation, trusted checkpoint acquisition and a training-normal
pilot. Pin revision/files and verify hashes; local_files_only, no remote code, no automatic
downloads. Measure cold load, end-to-end latency and Windows peak working set. Abort on
incompatibility/resource exhaustion without changing model, dtype or defaults silently.
Only then freeze the R6b.4 human-reviewed evaluation. No such execution occurred in R6b.2.
