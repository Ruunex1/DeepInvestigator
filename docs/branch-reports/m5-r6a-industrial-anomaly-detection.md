# M5-R6a — Industrial anomaly detection experimental closure

## Decision and scope

Select **resnet18-patchcore-v1 as the experimental specialized CV candidate for R6e**.
Keep historical defaults, API/mission behavior and the luminance tool contract unchanged.
This is one local frozen MVTec AD campaign, not production readiness, root-cause diagnosis
or evidence of cross-domain generalization. No threshold tuning or second experiment.

AnomalyDetector accepts decoded images and returns typed finite raw scores (higher means
more anomalous), fingerprinted metadata, optional calibration/threshold and original-coordinate
maps. Scores are not probabilities. ImageBaseline implements it while preserving legacy
service rounding, confidence heuristic and whole-image spatial reference (not localization).

PatchCore uses explicit SHA256-checked local ImageNet ResNet-18 weights, weights_only=True,
strict state loading, frozen eval/inference mode, RGB 224x224 resize without crop, ImageNet
normalization, layer2/layer3, 3x3 local averaging and 28x28 alignment: 784x384 descriptors.
Per-category normal-only fit streams into a seeded 10,000-vector reservoir, then an approximate
greedy coreset in a seeded 128-dimensional projection retaining 5,000 original vectors.
CPU four threads, batch one; exact chunked 1-NN (128 queries x 1,024 bank vectors), maximum
patch distance image score and interpolated original-coordinate map. No NxN distance matrix.
Safe numeric NPZ/JSON bank loading validates shape, finite values and configuration/fit identity.
Compared with canonical PatchCore: lighter ResNet-18, bounded preliminary reservoir, no score
reweighting, and explicitly documented interpolation/no smoothing. No backbone training.

The optional vision extra uses the explicit CPU index for Torch/torchvision, plus NumPy;
existing locked versions were preserved. Recorded versions: Torch 2.15.0+cpu, torchvision
0.29.2+cpu, NumPy 2.5.5, Pillow 11.3.0, Python 3.12.16. Default CI does not select extras;
Docker installs default dependencies only and excludes all local assets from build context.
No Docker rebuild or minimal-environment installation was performed during closure.

## Frozen protocol and audit

Campaign identifier `r6a4b-benchmark-v1-01`; successful pilot `r6a4a-pilot-20261217-02`.
Both detectors share category-specific sorted-then-random.Random(42)-shuffled official
train/good splits, fit count floor(4*N/5): Bottle 167/42, Cable 179/45, Metal Nut 176/44.
Calibration is the empirical 95th percentile, method higher (ceil(.95*(N-1))); prediction
is score >= threshold. Unrounded raw scores determine ranking metrics. Calibration uses
only held-back normal training images. Detectors receive no paths, defect labels or masks.
All 83/150/115 official test images are evaluator-owned and scored after configuration freeze.
See [frozen protocol](../architecture/anomaly-benchmark-v1.md) for precise definitions.

Read-only closure audit used independent pairwise AUROC, independent tied-threshold AP,
confusion counting and macro arithmetic from stored prediction records, never detector calls.
All **six combinations completed, 696/696 predictions, zero operational failures**. Ordered
membership, split/calibration identities, empirical thresholds, metadata and labels match
frozen manifests. All 1,001 source image and 248 mask file hashes match the manifest.
All 11 evaluated source hashes matched the working tree at audit start. The earlier real
pilot verified full decoding, mask validity, missing/orphan checks and cross-split duplicates;
closure independently rechecked content hashes, not a second inference campaign.

The independent row-run union component counter confirms every pixel denominator and
8-connected region count below. Only two finite float16 example maps per category and no
full score histograms were retained. **Full category pixel AUROC/AUPRO are recorded-only**:
their macro arithmetic is verified, but their values cannot be independently reconstructed
from six example maps. They must not be described as exact or fully independently verified.

## Image results — independently recomputed

| Detector | Category | AUROC | AP | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|---:|
| Luminance | Bottle | .496825 | .791973 | .850000 | .269841 | .409639 |
| Luminance | Cable | .455210 | .593897 | .590909 | .141304 | .228070 |
| Luminance | Metal Nut | .327957 | .760446 | undefined | .000000 | .000000 |
| Luminance | Macro | **.426664** | **.715439** | .720455* | **.137049** | **.212570** |
| PatchCore | Bottle | 1.000000 | 1.000000 | .984375 | 1.000000 | .992126 |
| PatchCore | Cable | .964580 | .979684 | 1.000000 | .728261 | .842767 |
| PatchCore | Metal Nut | .987781 | .997532 | .989011 | .967742 | .978261 |
| PatchCore | Macro | **.984120** | **.992405** | **.991129** | **.898668** | **.937718** |

*Luminance macro precision averages only two defined categories. Metal Nut predicted no
positives (TP=FP=0), so precision is undefined, not zero. Other macro metrics use three
equally weighted categories. AP is non-interpolated average precision; AUROC assigns ties
half credit. Undefined ratios are null; no zero imputation.

| Detector | Category | TP | FP | TN | FN |
|---|---|---:|---:|---:|---:|
| Luminance | Bottle | 17 | 3 | 17 | 46 |
| Luminance | Cable | 13 | 9 | 49 | 79 |
| Luminance | Metal Nut | 0 | 0 | 22 | 93 |
| **Luminance pooled** | **348 images** | **30** | **12** | **88** | **218** |
| PatchCore | Bottle | 63 | 1 | 19 | 0 |
| PatchCore | Cable | 67 | 0 | 58 | **25** |
| PatchCore | Metal Nut | 90 | 1 | 21 | 3 |
| **PatchCore pooled** | **348 images** | **220** | **2** | **98** | **28** |

Cable accounts for **25 of 28 missed anomalies** despite high ranking quality: the frozen
normal-only operating threshold does not guarantee high recall. No retrospective tuning.

## Pixel results — approximations recorded in campaign

| Category | Pixel AUROC | AUPRO | Positive pixels | Background pixels | Regions |
|---|---:|---:|---:|---:|---:|
| Bottle | .982077 | .935578 | 3,886,731 | 63,343,269 | 68 |
| Cable | .980681 | .924404 | 4,515,876 | 152,770,524 | 151 |
| Metal Nut | .980314 | .928674 | 6,602,541 | 49,747,459 | 132 |
| Macro | **.981024** | **.929552** | — | — | — |

Original-coordinate maps; zero ground-truth masks for normal images. Category-wide fixed
4096 bins of s/(1+s), no per-image normalization. Within-bin ties approximate ranks.
PRO averages overlap equally across **8-connected components**, not pixels or images;
background includes normal-image pixels. AUPRO uses piecewise-linear/trapezoidal integration
through FPR .3, interpolating the endpoint and dividing by .3. Luminance pixel metrics are
not applicable. Quantized portfolio examples cannot substitute for full raw-score validation.

## Recorded resources — not remeasured during closure

| Category | PatchCore load (s) | Fit (s) | Calibration (s) | Warm p50/p95 (s) | Category wall (s) |
|---|---:|---:|---:|---:|---:|
| Bottle | .201376 | 14.844338 | 52.775143 | 1.267074 / 1.313838 | 203.921770 |
| Cable | .196858 | 18.720591 | 63.231009 | 1.357249 / 1.408884 | 337.200214 |
| Metal Nut | .199913 | 15.360729 | 56.107618 | 1.259068 / 1.340020 | 258.761838 |

Campaign **809.440629 s**; process peak **525,328,384 bytes** (501 MiB), Windows
GetProcessMemoryInfo.PeakWorkingSetSize. This is a process-lifetime high-water mark, not
per-detector/category memory or machine RAM usage. >=6 GiB available-RAM gates passed.
Fit/calibration inclusive wall times include decoding; exclusive variants and decode,
ground-truth decode, metric, bank/artifact write times are in the private campaign. Warm
timings include preprocessing, search, map interpolation and result validation, excluding
file decoding, ground-truth scoring and disk writes. Category wall includes both detectors.
Each bank: 5,000x384 float32, **7,680,000 raw bytes**; serialized sizes 7,683,042 / 7,683,034 /
7,683,054 bytes. No performance guarantee beyond this local execution.

## Provenance and artifact preservation

Official weight URL is [ResNet-18 ImageNet1K V1](https://download.pytorch.org/models/resnet18-f37072fd.pth).
File size 46,830,571 bytes; official published prefix **f37072fd** verified. Full locally
computed fingerprint **f37072fd47e89c5e827621c5baffa7500819f7896bbacec160b1a16c560e07ec**;
no independently published complete checksum was established. This distinction is explicit.

| Artifact role | SHA256 |
|---|---|
| Raw campaign summary | `42e8a64ad00cb7ee6e7ef627f49b7293b007dc836e1427919c3d63c3b1f8c828` |
| Frozen evaluator manifest file | `488d1193a8d6dfff16190b95a69d503953da163f242388f105d9d8338d600a10` |
| Canonical dataset manifest identity | `c83a0194e4b7ad738ae53909bb31be3d116818e5c195b8f5e896adaae1d971a6` |
| Successful pilot summary | `9bb509c2988dd59ea6456eebff364e14f3251d517049aeaf7a1c557f6d0bd184` |
| Historical luminance summary | `9f36ead54e801dbf1cd98cb10d580e9eae4618f6686edce511e34d0d7d6a6479` |

Evaluated source fingerprints (byte-level; platform line endings can affect reproduction):

| Repository-relative source | Evaluated SHA256 |
|---|---|
| pyproject.toml | `c1e1f6271a9680e9237d94f024a55da5db8775940dda9d04917e5c5d7fc339f8` |
| uv.lock | `3d654587948980969885821ca5943d4056c317dcdb234895fcd94e4ef7d6cb5a` |
| scripts/run_anomaly_benchmark.py | `4ba6d9bdea58d0fcd7c96fbd3e128eb71ef22befd670fd3af16398ceb8f61106` |
| scripts/run_vision_cpu_pilot.py | `2436bd3d9cdf5f4568d1b6d74081c1e68a7b177cce0bcd98b1b5c9bfd0980e53` |
| vision/detector.py | `f419f6487e5ddc4f443c29aa16b34f22b55885c50b5ff248e96971e62f908adf` |
| vision/patchcore.py | `ce2a6952b5a76830c10e568f6b80ebada328196f33185e32014fde12574bfa3c` |
| vision/service.py | `f3cc95d383453b61f9fc02b12754f84a7cfe3649c06fc004aadb54ca262db1fe` |
| evaluation/anomaly_benchmark.py | `de1f2d3a01b7e7d1b0cf0287403a20e3dd4b85479b3b0753aeb6b2530e54473f` |
| evaluation/anomaly_metrics.py | `a53691b35177347ee0573db477cc64cd060d1762658845f462929f444c784615` |

Module paths in the last five rows are relative to src/deepinvestigator. Unchanged vision
package/model-contract hashes and all per-record/split/config hashes are retained privately
in the audit; no raw prediction records or label-bearing image paths are published here.

The completed campaign retains a stale active_evaluation pointing to the last combination;
it is a last-entered diagnostic marker, not evidence that execution remains active. Completed
statuses, full coverage and flushed records are the completion evidence. Two source keys
are absolute local paths, reducing portability and exposing local account/directory metadata.
The public report normalizes source keys; raw campaign JSON remains unchanged and private.

Closure-only code correction: optional NumPy/Torch imports now use lazy importlib loading,
matching existing provider isolation and allowing default mypy without vision extras. No
numerical operation, detector configuration, seed or threshold changed. The three evaluated
module hashes above identify the **pre-closure evaluated bytes**, not the import-only revised
files. Missing-dependency tests were adapted. No benchmark was rerun to claim identical new
measurements. The independent audit utility imports no detector and supports protected-file
hash verification; all original files are retained unchanged.

No images, masks, overlays, weights, banks, raw predictions, private filesystem paths or
machine-specific identifiers are committed. MVTec licensing restrictions still apply;
this closure grants no redistribution or hosted-demo permission.

## Validation

Initial R6a.5 full offline run: 533 tests collected, **526 passed, 3 skipped,
4 failed**. All four failures are pre-existing byte-fingerprint checks in
test_evidence_safety.py and test_evidence_safety_v2.py: the historical evidence-safety
design report and frozen challenge JSON have CRLF working-tree bytes, whereas their frozen
hashes describe LF bytes. Independently hashing LF-normalized bytes reproduces every
expected digest. Historical files were deliberately not rewritten or hash checks weakened.
No R6a tests failed. No repeat full-suite run was performed at that blocked stage.

Ruff passed; all 12 changed Python files passed scoped format checks; mypy passed on 67
source files; Git diff whitespace checks passed (existing line-ending notices only).
Protected-file rehash verified **1,370 original artifact/dataset files unchanged**.
Default app/R6a import isolation was checked with optional packages blocked. Default test
modules skip optional numerical checks when NumPy/Torch are absent. Docker/default CI were
reviewed statically, not rebuilt or remotely executed; no minimal-environment installation.

### R6a.5b — narrowly scoped Windows checkout portability

Verified the following expected SHA256 values directly against committed HEAD Git blobs,
not inferred from JSON equivalence or reformatted files:

| Historical contract | Committed Git blob SHA256 | Working-tree difference |
|---|---|---|
| Evidence-safety design Markdown | `74a9a2495c329847ce815b248174d51af788604e5e7222ba0074fcacf2fd017d` | CRLF only |
| Frozen challenge JSON | `024d15d35e66d1b287b98447c5f6b2d335f8bbfbfe0f1e2843b75287e6b7b010` | CRLF only |
| evidence_safety.py | `4e07815a4b0fa22a57a56f6c7b75280cc570b8b177a1655a593f71b4de7b08c4` | byte-identical |
| evidence_safety_runner.py | `0ceea891197bc05bfea254d1c5dd555d31bba8c9e3e3811e4989b9af63a211df` | byte-identical |
| run_evidence_safety_development.py | `2e97b809ecda6cebf6c8203d66e5004e0312afe7911e7038ebe4f215ef82fbdc` | byte-identical |

The four affected tests are:

- test_evidence_safety.py::test_frozen_dataset_and_annotation_isolation
- test_evidence_safety.py::test_paired_runner_makes_fresh_calls_and_counts_them
- test_evidence_safety_v2.py::test_v1_fingerprints_are_frozen
- test_evidence_safety_v2.py::test_v2_runner_uses_only_request_fields_and_fresh_calls

The first, second and fourth pass the challenge through the unmodified V1/V2 strict byte
loaders; the third verifies five frozen fingerprints. **Neither loader nor its expected
hash changed.** The new evaluator-owned HistoricalLFTextPath provides an explicit read-only
committed-LF view only for the two allowlisted UTF-8 Markdown/JSON paths. The tests opt into
that representation before invoking the original checks. It replaces CRLF only: not lone
CR, whitespace, JSON formatting, BOMs or other content. The three source-code contracts
still use raw bytes, as do local raw-report hashes and binary artifacts. No Git dependency
was introduced into default tests; Git blobs were used only to establish provenance here.

Six regression cases cover both original loaders, temporary CRLF fixtures, rejection of
genuine whitespace/content modification, nonallowlisted binary/raw-report/source files,
strict UTF-8 and preserved lone CR. They also show that a plain Path still causes each
strict loader to reject CRLF raw bytes. Historical files are never rewritten, expected
hashes never changed, assertions never skipped or relaxed to semantic equivalence.

Targeted validation: original four tests **4 passed**; both affected modules and new
regressions **43 passed**. No repository-wide normalization, Git configuration changes,
inference, model fitting, dependency changes or benchmark rerun.

Final R6a.5b validation after the focused gate: full offline suite run **once**, **536 passed,
3 skipped, 2 third-party deprecation warnings**, 65.43 seconds. Ruff passed; all **16 changed
Python files** passed scoped formatting; mypy passed on **68 source files**; Git diff checks
passed. The existing closure audit again verified **1,370 protected files unchanged**.
No historical byte changes, model inference, benchmark rerun, push or PR. Staging is limited
to the R6a implementation/documentation and the explicit text-provenance fix; unrelated
working-tree changes and untracked instructions/editor files remain outside the commit.

## Closure commit file scope (23 files)

- Documentation: [README](../../README.md), [TASKS](../../TASKS.md),
  [detector ADR](../adr/0016-bounded-cpu-patchcore.md),
  [benchmark protocol](../architecture/anomaly-benchmark-v1.md), this closure report.
- Packaging: [pyproject.toml](../../pyproject.toml), [uv.lock](../../uv.lock).
- Vision: [detector.py](../../src/deepinvestigator/vision/detector.py),
  [patchcore.py](../../src/deepinvestigator/vision/patchcore.py),
  [service.py](../../src/deepinvestigator/vision/service.py).
- Evaluation: [anomaly_benchmark.py](../../src/deepinvestigator/evaluation/anomaly_benchmark.py),
  [anomaly_metrics.py](../../src/deepinvestigator/evaluation/anomaly_metrics.py),
  [text_provenance.py](../../src/deepinvestigator/evaluation/text_provenance.py).
- Scripts: [audit_anomaly_campaign.py](../../scripts/audit_anomaly_campaign.py),
  [run_anomaly_benchmark.py](../../scripts/run_anomaly_benchmark.py),
  [run_vision_cpu_pilot.py](../../scripts/run_vision_cpu_pilot.py).
- Tests: [test_anomaly_benchmark.py](../../tests/unit/test_anomaly_benchmark.py),
  [test_anomaly_detector.py](../../tests/unit/test_anomaly_detector.py),
  [test_patchcore.py](../../tests/unit/test_patchcore.py),
  [test_vision_pilot.py](../../tests/unit/test_vision_pilot.py),
  [test_evidence_safety.py](../../tests/unit/test_evidence_safety.py),
  [test_evidence_safety_v2.py](../../tests/unit/test_evidence_safety_v2.py),
  [test_text_provenance.py](../../tests/unit/test_text_provenance.py).
