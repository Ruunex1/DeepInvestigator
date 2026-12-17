# Frozen visual observation evaluation v1 — R6b.4a

Status: prepared, **not executed**. Human pre-inference references remain blank/unreviewed.
No human semantic correctness or independent review is claimed.

## Freeze and exposure

Public opaque asset/hash inventory: [visual_observations_v1.json](../../evals/datasets/visual_observations_v1.json).
Private package: ignored `data/processed/vlm-benchmark-v1/`; never publish its original
images, private labels, references or generated text without a separate MVTec licensing
review. Existing CC BY-NC-SA restrictions remain; no new redistribution authorization.

- Sample identity: `f5176924b48e40331c6eb72d76a338d880ff518d94fca89b68deef5edbf9a9a9`.
- Model configuration identity: `786da3ee28d8b93bc2dbfe2408f2641fcc4d9800f10c439d055c23b3a7740f1b`.
- Complete freeze (sample, configuration, source identities):
  `878811d17c6199a72c1e52fdd421b00836ef1eebe32932e3c5814f1d90ddc44c`.

Reused successful pilot c2a388e686364d808db2de398955d500: checkpoint
HuggingFaceTB/SmolVLM2-500M-Video-Instruct, revision
`4cde9d208e19519c36917aa170fffc7e381aa0ad`.
Prompt hash `19fdbc1b79360a5f42466d9deffb5b5c830a4d0a5e927f942d62d5afe2d8b0d0`;
generation hash `5dd0e7b4878077202858c4984c1c3ebb6a08622967e3f329465c61af865c399e`.
All snapshot fingerprints, installed runtime versions, output schema and processor/config
identities were checked against this pilot without loading a model. Service configuration
hash remains `ab5e9d34adf1f7ff452a75509adf61bb3025db1966db5c1b3718a3ee6ef033d1`.
Source hashes freeze the exact working-tree byte representation; line-ending/source
changes fail closed rather than silently becoming the same experiment.

CPU FP32, four threads, batch one, greedy decoding, 384 generated tokens, 1536 input
tokens, one 512-square crop and 64 visual tokens remain unchanged. Same 180s load / 120s
request deadlines, 6 GiB available-memory preflight, 2 GiB reserve and 5 GiB monitored
worker-peak gate. No OS-enforced allocation cap. Diagnostics remain enabled as in the
successful pilot, retaining at most 8000 raw characters privately. No prompt tuning,
schema changes, output deduplication, model comparisons or dependency changes.

**Prior R6a exposure:** these official test images were already part of project-level
anomaly-detector evaluation. This is a frozen cross-component evaluation, not pristine
project-wide held-out data or a new generalization claim.

Selection uses one local Random(42), category order bottle/cable/metal_nut, and sorted
POSIX relative input paths. Per category: sample five normals; sort anomaly-type keys,
shuffle keys, shuffle each sorted type bucket, then pop one image per type round-robin
until five anomalies are selected. Finally shuffle the 30-image schedule with that same
RNG. Type coverage is 3/5/4 respectively. Each category has exactly five normal and five
anomalous images; all 30 content hashes are distinct and verified. No masks were read.
Private manifest contains split/type/path labels only for evaluator-side sampling/scoring.
Adapter input remains solely metadata-free RGB pixels and the fixed task literal.

## Pilot limitation: prompt-example overlap

The successful pilot's description equals the prompt example, both observations repeat
the example observation verbatim, and its appearance/limitation also match the example.
The exact excess duplicate rate for that pilot's observations is 1/2. This suggests
possible example copying/anchoring and weak specificity; it does not prove that the visual
claim is false or that the image was ignored. Do not equate valid JSON/natural EOS with
visual correctness. The prompt stays frozen despite this limitation.

All three pilot directories remain intact. Private preservation manifest records hashes
of all five original pilot files; these were rechecked unchanged after preparation.

## Human review BEFORE inference

1. Open local `data/processed/vlm-benchmark-v1/review/index.html`. Click each opaque image
   for original resolution. These are byte-identical originals copied to opaque filenames.
2. Copy `references.template.json` to `references.completed.json` in that review directory.
   Review only pixels and blank template, not private labels/masks or future predictions.
3. Enter visible object/attributes, irregularities, useful required observations,
   ambiguous/unobservable details and visually unestablishable claims. Do not manufacture
   answers from defect labels. A normal label is not proof of no visible irregularity.
4. Enter reviewer identity and mark reviewed only after inspection. If nothing can be
   established, explain ambiguity rather than inventing an attribute. Abstention expectation
   may remain null when the reviewer cannot judge it. Empty useful-observation sets are
   allowed but yield undefined coverage where the total denominator is zero.
5. Review all 30 entries; the runner refuses blank/incomplete annotations. Flags are human
   attestations, not proof of independence. Record reviewer relationship when publishing.

Completed references are snapshotted into the fresh run directory **before model loading**.
No reference text is passed to the service/worker. Reference hash binds later scoring.

## Runner, failure accounting and provenance

[Runner CLI](../../scripts/run_visual_observation_benchmark.py),
[selection/automatic evaluation](../../src/deepinvestigator/evaluation/visual_observations.py),
[human scoring](../../src/deepinvestigator/evaluation/visual_human_scoring.py).

One resident worker, sequential service calls, no other CV/NLP model construction. Stop
unrelated model workloads before running. Fresh UUID run directory, no overwrite/resume,
no retries or worker restart. Existing worker policy terminates on inference failure;
remaining scheduled images are explicitly recorded as not attempted. Startup/config
failure also records all 30 rows. Nonfatal asset decoding failures may continue but never
inherit prior-image tokens/raw output. Interrupted inference closes the worker and records
the remaining schedule without making further calls. Disk/OS failure may still prevent
complete writes; inspect flushed JSONL rather than claiming completion.

Each JSONL row includes opaque asset/hash, evaluator-only category/truth, attempted status,
operational outcome, bounded raw text, unchanged structured result, evidence provenance,
warm elapsed time, reported tokens/diagnostics and memory. Flush after every row.
Service validates evidence/config/schema identity. Source/configuration drift fails closed.
The summary records cold model-factory load and full startup wall time, available RAM,
worker lifetime peak/method, cleanup, automatic metrics and human-scoring pending status.
Hard-kill memory peaks may miss allocations after the last sample; parent allocations are
not worker memory. Reported token totals may omit work lost in timeout/crash responses;
they are not guaranteed exact consumed-token counts in those cases.

## Automatic metrics (not human visual correctness)

Let N=scheduled (30), A=service attempts, V=accepted structured service results (including
valid abstentions), D=accepted determinate appearance decisions. Failed/skipped assets stay
in N. Null is used for every zero denominator; no zero imputation.

| Metric | Definition |
|---|---|
| Accepted schema validity | V/N and V/A; includes the existing termination/output contract, not syntax-only parsing |
| Operational coverage | V/N; valid abstentions count as completed |
| Appearance confusion | TP/FP/TN/FN on D only; visible_irregularity is positive, no_visible_irregularity negative |
| Balanced accuracy | 0.5*(TP/(TP+FN)+TN/(TN+FP)); null unless both decided classes exist |
| Decision coverage | D/N; always shown with decided-only accuracy |
| Indeterminate rate | (V-D)/V, plus count |
| Abstention rate | accepted status=abstained / V, plus count |
| Exact duplicate observations | sum within-image (count minus unique normalized texts) / total observation texts |
| Warm latency | p50/p95 across A, including failed attempts; linear interpolation at (n-1)*q |
| Tokens | Sum reported input/output/visual counts; per-row values retained, missing-response caveat above |

Duplicate normalization is Unicode NFKC, casefold and collapsed whitespace, preserving
punctuation. Descriptions are excluded from this duplicate metric; no outputs are changed.
No deduplication across different images. A balanced selected sample is not factory prevalence.
Ground-truth anomaly labels do not establish claim-level visual correctness or root causes.

## Separate human semantic scoring AFTER inference

The runner prepares `human-scoring.template.private.json`, bound to raw-record and frozen
reference hashes. Inspect original images and completed references alongside predictions.
Copy to a completed scoring file. Human reviewers split compound description/observation
claims, preserving every source including repeated observations, and classify each atomic
claim supported/unsupported/unassessable. No automatic or VLM correctness judge.

- Supported/unsupported rates: respective atomic counts / all human-reviewed atomic claims;
  unassessable claims remain in the denominator and are separately counted.
- Useful coverage: unique covered pre-reference observation indices / all useful reference
  observations across scheduled assets, including operational failures. Duplicate model
  claims cannot inflate this numerator.
- Abstention appropriateness: human-judged appropriate abstentions / all reviewed actual
  abstentions. Null if there were none. Failed operations are not semantic abstentions.
- Description/observation claims form these claim-rate denominators; abstention reasons
  are assessed through appropriateness. No independent review is inferred from flags.

Score invocation requires every output reviewed, complete verdicts and matching provenance.
Human metrics are never silently substituted with label-based appearance accuracy.

## Commands (no real benchmark executed during preparation)

After completing the 30 pre-inference references, Windows CMD:

```cmd
REM Run from the repository root.
".venv\Scripts\python.exe" scripts\run_visual_observation_benchmark.py run --package "data\processed\vlm-benchmark-v1" --references "data\processed\vlm-benchmark-v1\review\references.completed.json" --snapshot "data\processed\vlm\pinned-flat" --dataset-root "data\raw\mvtec_ad"
```

After manually completing post-inference scoring (replace RUN_ID):

```cmd
".venv\Scripts\python.exe" scripts\run_visual_observation_benchmark.py score --package "data\processed\vlm-benchmark-v1" --references "data\processed\vlm-benchmark-v1\runs\RUN_ID\references.frozen.private.json" --run "data\processed\vlm-benchmark-v1\runs\RUN_ID" --scores "data\processed\vlm-benchmark-v1\runs\RUN_ID\human-scoring.completed.private.json"
```

Planning estimate only: 30*18.484s + 11.797s = about 9.4 minutes at the single pilot's
timing. Allow roughly 10-30 minutes; longer generations may approach 30*120s + 180s
(63 minutes plus IO overhead). A fatal worker failure stops further inference early.
These are not measured benchmark timings and exclude human review time.

## Preparation validation

113 affected offline tests passed, including fake-service/worker failure accounting,
provenance, cleanup, sample determinism/balance/type diversity, duplicate metrics, undefined
denominators and human-review/scoring gates. Repository Ruff, changed-file formatting,
mypy (74 source files) and Git whitespace checks passed. Existing Starlette/httpx
deprecation and LF/CRLF notices remain. Private image/reference exclusion was checked
with Git; 30 original-image hashes and all five pilot-file preservation hashes matched.
Only package preparation and offline validation were executed, not the real benchmark.
