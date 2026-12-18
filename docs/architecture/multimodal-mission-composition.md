# Native multimodal mission composition (M5-R6e.3)

## Explicit configuration

Defaults are unchanged: Mock retains echo_objective + search_documents, ordinary
investigation uses search_documents, iteration and multimodal tools are disabled.
All settings below use the `DEEPINVESTIGATOR_MISSION_` prefix. They can also be
passed as `MissionSettings` to `create_app(mission_settings=...)`.

| Suffix | Default / purpose |
| --- | --- |
| ITERATIVE | false; explicit execution-policy opt-in |
| MAX_ROUNDS | 4; includes final no-tool round |
| MAX_STEPS | 10; enlarge explicitly for longer multimodal missions (e.g. 30) |
| ANALYTICS_DIRECTORY | unset; setting enables validated native factory analytics |
| VISION_ENABLED | false; enables native inspect_image |
| VISION_CONFIG | approved JSON containing the existing PatchCoreConfig fields |
| VISION_WEIGHTS | approved local weights; SHA256 pinned by PatchCoreConfig |
| VISION_BANK | existing numeric NPZ memory-bank artifact, including calibration |
| VISION_FIT_SHA256 | approved fit-split fingerprint checked by load_bank |
| VISION_CATEGORY | must match PatchCoreConfig category |
| VISION_ROOT | trusted local MVTec root |
| VISION_MANIFEST | private validated asset manifest |

Analytics or vision requires ITERATIVE=true. Enabled invalid/missing inputs raise
at app construction. The existing weights and bank loaders are used once; no
training, downloads or fallback detector exists. Disabled vision does not import
optional torch/numpy dependencies or require artifacts. Resources are initialized
once at app composition and analytics is closed at lifespan shutdown. The in-memory
read-only SQLite connection uses serialized access across FastAPI worker threads.
A separately injected MissionService continues to own its composition.

When either modality is enabled, the evidence registry contains search_documents,
plus query_dataset/calculate_statistics for analytics and inspect_image for vision.
Diagnostics, VLM and video tools are not included. No category/filename/ID matching
joins MVTec assets with fictional operational records.

## Single execution and promotion

Mission execution uses a small registry execute_mission hook. Only exact native
analytics and PatchCore tool implementations enter the evidence path. Analytics
collectors execute each backend once. The image tool resolves a schema-validated
opaque asset ID through the trusted catalog, verifies declared category and SHA256
against bounded bytes, and invokes native PatchCore once. Unknown IDs, paths and
URLs are rejected. Image bytes and dense maps are not sent to the provider.

Evidence is staged locally, the complete result is validated, and provider-visible
observations plus deterministic evidence_ids are bounded to 64 KiB before the
atomic merge into mission evidence. Failures are sanitized and retain previous
evidence. Registry names alone do not grant promotion privileges. Step/tool budget
accounting, tracing and durable conversation/cursor writes remain in MissionService.
Batch limits and typed row/record bounds also apply. No localization artifacts are
claimed: the existing legacy observation persistence is not compatible with native
detector-map persistence and is intentionally not reused.

Findings citing numerical, visual or mixed evidence still fail closed before text
semantic verification. R6e.4 is required before accepting them. Anomaly scores are
non-probabilistic distances, not defect diagnoses or causal explanations.

## Validation and deployment limits

Offline integration tests load the existing generated factory-operational-v1 dataset
without regenerating it and exercise real record/statistics queries, native evidence
promotion, provider-visible IDs, dependent arguments and checkpoint recovery.
API composition covers analytics-only, vision-only and combined configurations.
PatchCore loader/prediction calls use deterministic fixtures: real ML inference and
real artifact loading are not certified by these tests. A missing approved persisted
bank is an explicit live-vision blocker; never fit a replacement implicitly.
Existing synchronous mission HTTP execution and single-process checkpoint limits
remain unchanged. This work does not claim production concurrency/job scheduling.
