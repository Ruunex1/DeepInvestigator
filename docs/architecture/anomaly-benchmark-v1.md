# Frozen anomaly benchmark v1 (M5-R6a.4b.1)

Implemented, synthetic-tested, **not executed on real images**. No detector hyperparameter
changes or dependency changes. This is a new experiment, not a rewrite of historical results.

## Protocol

Exactly luminance-zscore-v1 and resnet18-patchcore-v1, sequentially for Bottle, Cable,
Metal Nut. Each category starts from sorted POSIX-relative official train/good paths;
an independent Python random.Random(42).shuffle selects floor(4*N/5) fit images followed
by the remaining calibration images, preserving shuffled execution order. Thus:

| Category | Fit | Calibration | Official test |
|---|---:|---:|---:|
| Bottle | 167 | 42 | 83 |
| Cable | 179 | 45 | 150 |
| Metal nut | 176 | 44 | 115 |

Both detectors share exact memberships. The evaluator hashes all images and test masks,
saves the complete evaluator-only manifest before fitting, and verifies content again
on access. Detectors receive decoded copies with filename/info removed, never labels,
defect names, original paths or masks. Masks are read only after prediction. Dataset
and ordered split fingerprints use canonical sorted-key JSON SHA256. Test paths are
visited lexicographically. No subsampling of the 348 test images.

Raw scores are not rounded. Calibration is empirical 95th percentile using **higher**:
sorted_scores[ceil(.95*(N-1))]. Prediction is **score >= threshold**, including ties;
ties can make the observed false-positive fraction exceed 5%. Zero thresholds are valid
in the evaluator wrapper; the historical luminance API is unchanged. Thresholds, calibration
scores, split identity and final model metadata are saved before test prediction. Neither
thresholds nor model settings are tuned on test results.

The successful pilot PatchCore settings remain 224x224 RGB, ImageNet normalization,
ResNet-18 layer2/layer3, 384 dimensions, 784 patches, 10,000 candidates, 5,000 bank vectors,
128-dimensional projected coreset, query/bank chunks 128/1024, seed 42, CPU four threads,
batch one, maximum patch Euclidean 1-NN image score. No score reweighting. The exact
weight SHA256 is f37072fd47e89c5e827621c5baffa7500819f7896bbacec160b1a16c560e07ec.

The historical [luminance report](../../data/processed/vision/baseline_report.json) and
[successful pilot](../../data/processed/vision/r6a4a-pilot-20261217-02/pilot.json) are separate
references, never overwritten, recalculated or pooled into the new benchmark.

## Metrics

- Image AUROC: probability a random positive outranks a negative, tied scores count 0.5.
- Average precision: non-interpolated sum of recall increments times precision, processing
  equal-score groups together; not trapezoidal PR area.
- Precision TP/(TP+FP), recall TP/(TP+FN), F1 2TP/(2TP+FP+FN), confusion counts and
  sample/positive/negative counts. AUROC needs both classes; AP and recall need positives;
  undefined ratios are null, never silently zero. Empty image input is invalid; the runner
  records null metrics if all predictions fail. Macro averages weight available categories
  equally and report the available-category denominator. Partial-run scores are explicitly
  conditional on completed image predictions and cannot be advertised as full test results.
- PatchCore pixel AUROC and AUPRO are explicitly **histogram approximations**. All raw
  map scores use the same fixed monotonic transform s/(1+s), then floor(4096*value) bins.
  This is not per-image normalization; no test-dependent range/normalization is fitted.
- Original-coordinate maps and binary ground truth; normals contribute all-zero masks
  and their entire background to the FPR denominator. Defect components are **8-connected**.
  Each component contributes equal weight to PRO irrespective of area; normals have no
  components. Descending bin-threshold curves start with no pixels predicted anomalous.
  AUPRO uses piecewise-linear/trapezoidal integration, interpolates the FPR=0.3 endpoint,
  and divides area by 0.3. Pixel AUROC treats within-bin scores as ties. Missing positive
  pixels or negative pixels makes AUROC unavailable; missing regions/background makes
  AUPRO unavailable. Luminance pixel metrics are not applicable.
- Histogram aggregation retains three 4,096-entry arrays (~96 KiB), not campaign maps.
  Connected components use per-image visited flags and compact pixel-index storage;
  at most four million pixels per image, matching detector map limits. Temporary NumPy
  conversions and detector Python map lists still consume per-image RAM. There is no
  concatenation of full-resolution maps/masks across images or categories.
- Approximation may merge close score thresholds, especially at high distances where
  s/(1+s) compresses differences. No universal error bound is claimed. Tests compare
  with independent exact pairwise/threshold references and expose intentional within-bin ties.

## Resources, provenance and artifacts

The entrypoint requires >=6 GiB OS-reported available RAM before initialization and at
each category. It creates a new ignored output directory and refuses overwrite. It never
downloads weights or synchronizes packages. Runtime imports/versions are checked against
the lockfile by the pilot helper. Installed distribution versions, lock/config/source hashes,
weight hash/size, dataset/split identities, CPU identity, seed and thread policy are recorded.

Timers use perf_counter: model loading (including local hash/state validation), fit and
calibration wall times, plus exclusive-of-decoding variants; warm test prediction p50/p95
using linear quantiles; image decoding/hash verification, ground-truth decoding, pixel metric
processing, prediction/artifact writing, category and campaign wall times. A calibration
normal performs untimed warm-up. Prediction timing includes preprocessing, exact search,
map interpolation and result validation, excluding file decoding/pixel scoring/artifact I/O.
Fit/calibration inclusive times overlap their separately reported decoding times. Manifest
and campaign-summary writes are included in wall time, not per-prediction write totals.

Peak process memory is the OS process-lifetime high-water mark, **not an isolated category
peak**: Windows GetProcessMemoryInfo.PeakWorkingSetSize or Linux getrusage.ru_maxrss.
Reports include the measurement method and scope, and actual bank file size plus raw
vector count/bytes. No per-category reset of the OS peak is implied.

Every prediction/failure is flushed to evaluator-owned JSONL with relative path, label,
content hash, raw score, prediction, latency and detector fingerprint when prediction
succeeds. Progress snapshots and campaign status survive exceptions/KeyboardInterrupt
(not uncatchable process termination); after a hard kill, inspect flushed JSONL rather
than trusting a stale running status. Image-score and pixel-image coverage are separate.
Operational failures yield partial status; earlier completed results remain. Calibration
or fit errors abort the campaign instead of silently changing the protocol.

Predefined examples: lexicographically first normal and first anomalous image per category,
independent of prediction success/quality. PatchCore saves only these six float16 original
coordinate maps (NPZ) and <=512px overlays using the fixed score transform. Quantization
is **artifact-only**: metrics use raw float scores. No original-image copies or mask copies.
All outputs remain local-only under dataset licensing restrictions.

## Later authorized execution — Windows CMD

```cmd
REM Run from the repository root.
.venv\Scripts\python.exe -B scripts\run_anomaly_benchmark.py --output data\processed\vision\r6a4b-benchmark-v1-01
```

Use a different fresh suffix if that directory exists. No benchmark was run in this stage.

**Estimates, not measurements:** pilot warm prediction 1.346 s suggests about 11 minutes
for 348 test + 131 calibration PatchCore predictions alone. Three coresets and 522 feature
extractions add work; full-resolution component traversal and image I/O have not been
measured. Budget roughly **20–90 minutes**, with substantial uncertainty. Expected outputs
roughly **35–50 MB**: ~23 MB raw banks, <=10 MB selected float16 maps before compression,
small overlays/JSON. Reserve 100 MB. No all-image anomaly maps are retained.
