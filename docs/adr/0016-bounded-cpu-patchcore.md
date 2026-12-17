# Bounded offline industrial anomaly detectors (M5-R6a.2/R6a.3)

Status: implemented; local real-backbone pilot and single frozen MVTec campaign completed.
See the [R6a closure](../branch-reports/m5-r6a-industrial-anomaly-detection.md) for audited
results and limitations. No production integration or generalization claim.

## Decision

The framework-independent AnomalyDetector protocol accepts decoded Pillow images and
returns finite nonnegative scores (higher means more anomalous), detector/config identity,
optional threshold/calibration identity, original dimensions and optional distance maps.
Scores are not probabilities. Luminance ImageBaseline implements it; its existing service,
tool payloads, rounding, confidence heuristic and historical artifact IDs remain unchanged.
PatchCore is NOT registered in production tools, APIs or mission evidence.

PatchCoreDetector uses explicit full SHA256-verified local weights, weights_only loading,
strict state-dictionary validation, frozen ResNet-18 eval mode and CPU inference mode.
There is no downloader, random-weight fallback or luminance fallback. The injected
extractor constructor exists for offline synthetic tests; do not identify synthetic
features as pretrained inference.

Frozen transforms: RGB direct 224x224 bilinear resize (no crop), ImageNet normalization,
layer2/layer3, padded 3x3 average aggregation, bilinear layer3 alignment to 28x28,
384 channels and 784 patch descriptors. The image score is maximum Euclidean 1-NN
distance; maps use bilinear interpolation to original coordinates, without smoothing.
Resizing can hide fine defects. This is a PatchCore-style variant, NOT canonical
WideResNet PatchCore: ResNet-18, bounded reservoir before projected coreset selection,
and no image-score reweighting. No pretrained backbone training occurs.

## Bounds and reproducibility

- Seed 42 via local generators; CPU four Torch threads, batch one. Thread setting is
  process-wide and occurs only on explicit detector execution, not import.
- At most 10,000 candidates (14.65 MiB float32), 5,000 final bank vectors (7.32 MiB),
  projection 384x128 and projected candidates 10000x128 (4.88 MiB).
- Greedy farthest-first selection: at most 5,000 iterations; O(N*128) scratch,
  never NxN distances. This worst-case CPU work can still be slow; pilot with small caps.
- Query chunks <=128, bank chunks <=1024: at most 0.5 MiB distance matrix.
- Original map limited to four million pixels. Serialized Python float lists cost much
  more than raw float32; resident-memory bounds are estimates, not measured peaks.
- One category per bank. fit_normal accepts a streamed normal-only fit split and requires
  its SHA256 fingerprint; callers must enforce train/good and exclude calibration/test.
- Caller supplies normal-only calibration threshold and identity, never optimized on test.
- Artifact identity covers category, algorithm, seed, transforms, weights, resource caps,
  fit-split fingerprint and calibration; bank persistence uses numeric NPZ + JSON, no pickle.
  Loading checks ZIP members/size, NPY headers, dimensions, dtype, finite values and expected
  configuration/weight/fit identity before replacing state. Exclusive saving prevents overwrite.

## Dependency verification (2026-12-17)

Official CPU wheel metadata was read for torchvision 0.29.2+cpu on win_amd64 and
manylinux_2_28_x86_64. Both require Python >=3.10, !=3.14.1; numpy;
torch >=2.14.0; pillow >=5.3.0, !=8.3.*. Optional gdown/scipy extras are unused.
Thus existing Torch 2.15.0+cpu and Python 3.12 satisfy metadata requirements.
The py3-none wheels are Python-version-independent; Linux needs glibc >=2.28.
Runtime ABI loading remains untested until installation is authorized.

Sources:
- [Official CPU index](https://download.pytorch.org/whl/cpu/torchvision/)
- [Windows metadata](https://download-r2.pytorch.org/whl/cpu/torchvision-0.29.2%2Bcpu-py3-none-win_amd64.whl.metadata)
- [Linux metadata](https://download-r2.pytorch.org/whl/cpu/torchvision-0.29.2%2Bcpu-py3-none-manylinux_2_28_x86_64.whl.metadata)
- [0.29.2 build requirements / ABI policy](https://github.com/pytorch/vision/blob/v0.29.2/setup.py)
- [Official ResNet weights definition](https://github.com/pytorch/vision/blob/main/torchvision/models/resnet.py)

ResNet18_Weights.IMAGENET1K_V1 uses
https://download.pytorch.org/models/resnet18-f37072fd.pth (about 44.7 MiB).
The filename exposes SHA256 prefix f37072fd, NOT a full checksum. No independently
published full digest was established in this inspection; production construction requires
a trusted full 64-character digest. A later authorized download must record the full
digest/provenance and verify the official prefix; merely hashing an arbitrary file does
not establish authenticity. Do not use the weights enum, which can download implicitly.

The optional vision extra pins torchvision and explicitly declares NumPy. Both Torch and
torchvision use the existing explicit CPU index. uv lock added only torchvision packages;
existing locked versions remain unchanged. No environment synchronization was performed.

## Later setup / pilot (not executed; separate authorization required)

```powershell
uv sync --locked --extra vision
# After separately obtaining and verifying weights, inspect its complete digest:
Get-FileHash -Algorithm SHA256 data/processed/vision/weights/resnet18-f37072fd.pth
uv run --no-sync pytest -q tests/unit/test_anomaly_detector.py tests/unit/test_patchcore.py
```

Small real CPU pilot should explicitly construct PatchCoreConfig with reservoir_size=256,
bank_size=32, category and approved weight_sha256; use from_local_weights, then fit_normal
on a fixed small subset of official training normals with a hashed split manifest. Predict
only another training-normal image, record extraction/fit time and peak RAM, and save to a
fresh ignored run directory. Do not touch the official test set. No pilot CLI or benchmark
has been added in this implementation stage. Full 10k/5k settings require measured review.

Example pilot command after explicit authorization (set VISION_WEIGHTS, trusted
VISION_SHA256, VISION_CATEGORY and VISION_TRAIN_NORMAL to approved local paths/category;
the last path must be one official training-normal image, not a test asset):

```powershell
@'
import os
import time
from pathlib import Path
from PIL import Image
from deepinvestigator.vision.detector import fingerprint
from deepinvestigator.vision.patchcore import PatchCoreConfig, PatchCoreDetector
import hashlib
path = Path(os.environ["VISION_TRAIN_NORMAL"])
config = PatchCoreConfig(category=os.environ["VISION_CATEGORY"],
    weight_sha256=os.environ["VISION_SHA256"], reservoir_size=256, bank_size=32)
started = time.perf_counter()
detector = PatchCoreDetector.from_local_weights(config, Path(os.environ["VISION_WEIGHTS"]))
with Image.open(path) as image:
    detector.fit_normal([image], fit_split_fingerprint=fingerprint(
        [hashlib.sha256(path.read_bytes()).hexdigest()]))
    result = detector.predict(image)
print({"seconds": time.perf_counter() - started, "score": result.anomaly_score})
'@ | uv run --no-sync python -
```

This single-image self-reference pilot checks execution only, not detection quality,
generalization or meaningful latency statistics. Measure peak RSS separately in a later
authorized profiling run; the printed wall time includes construction, fit and prediction.

Default CI has no Torch requirement: optional numerical tests skip if Torch/NumPy are absent;
contract and legacy tests still run. With optional dependencies, all model inputs are synthetic
and feature extractors injected. No MVTec assets or model weights are needed.
