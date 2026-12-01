# M4 branch report: multimodal evidence

## Outcome

Implemented a local, controlled MVTec AD image-evidence baseline on
`feat/m4-multimodal-evidence`. The data source remains MVTec AD, documented in
the [data card](../data_card.md) as CC BY-NC-SA 4.0. No raw image, mask, label,
or derived visual artifact is committed.

## What changed

- Added a typed `analyze_image` native tool that accepts only opaque asset IDs.
  It resolves an asset via the restricted manifest, returns an image-level
  prediction, anomaly score, confidence semantics, model version, full-image
  spatial reference, and evidence ID.
- Added the transparent `luminance-zscore-v1` baseline. It calibrates exclusively
  on the official `train/good` split; it is explicitly not a defect-localization
  or diagnostic model.
- Wrote inference artifacts under ignored `data/processed/vision/`, separately
  from prompts and tool outputs.
- Added a bounded video sampling planner. It records frame indices and timestamps
  and states that unsampled intervals cannot support claims. MVTec AD has no
  video, so no video decoder or fabricated video evaluation was added.
- Added image-level precision and recall with true/false-positive/negative counts
  and `None` for undefined denominators.

## Actual local baseline result

`scripts/run_vision_baseline.py` was run on the locally acquired MVTec AD
`bottle` category. It calibrated on the 209 official train-good images and
evaluated 83 official test images at a threshold of 3.0:

| Metric | Result |
| --- | ---: |
| True positives | 5 |
| False positives | 1 |
| True negatives | 19 |
| False negatives | 58 |
| Precision | 0.8333 |
| Recall | 0.0794 |

This deliberately simple baseline has very poor recall. The result is useful as
an honest, reproducible floor, not evidence of production-quality anomaly
detection. The generated report is ignored because it contains restricted
dataset-derived results.

## Verification

- `ruff check src tests scripts` passed after formatting.
- `mypy src` passed.
- `pytest -q` passed: 27 tests, with one pre-existing third-party Starlette
  deprecation warning.

## Next step

Replace this transparent floor with a calibrated anomaly-detection model only
after selecting a model appropriate for MVTec AD and adding a held-out protocol;
do not claim defect localization until the model returns spatial predictions.
