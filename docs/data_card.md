# Data card: factory-v1 (D0 foundation)

## R6d.1 synthetic operational tables

`factory-operational-v1` is generated offline from a fixed UTC reference time
(2026-02-01) and seed 42. It contains three fictional production lines and
machine IDs already used by the revision-2 manuals: M-A-01, M-B-01, M-C-01.
The operational source tables are ignored CSV files under `data/synthetic/`;
the manifest stores SHA-256 per table, row counts, seed, reference time and
generator version. No MVTec image is linked to these operational records.
`asset_id` in inspections is null; this avoids implying an actual industrial
relationship. No defect labels or private scenario answers are in the output.

Reproduce and validate from the repository root:

```bash
uv run python scripts/generate_factory.py --output data/synthetic/factory-operational-v1
uv run python scripts/validate_factory.py --input data/synthetic/factory-operational-v1
```

Generation refuses an existing output directory. Use a fresh directory for a
different seed. Manual PDF bytes are not reproduced by this generator; their
current hashes are recorded in the document table and rechecked on validation.
The synthetic sensor excursions, missing values, sampled defects, maintenance,
small-denominator batches and unrelated deviations permit investigation
exercises, but cannot establish causal relationships or real defect rates.
These records do not constitute evaluation missions or reviewed ground truth.

## Purpose

`factory-v1` will combine fictional factory records with real benchmark images for
an evidence-grounded investigation portfolio. The real images are visual benchmark
assets only: they are not records from the fictional factory and no synthetic link
is presented as a real industrial observation.

## Real visual source

The selected source is [MVTec AD](https://www.mvtec.com/research-teaching/datasets/mvtec-ad),
using `bottle`, `cable`, and `metal_nut` after a local, licensed acquisition. The
official page describes more than 5,000 industrial inspection images across 15
categories, including defect-free training images, normal/anomalous test images,
and pixel-precise anomaly annotations. Its declared licence is CC BY-NC-SA 4.0.

The source registry is [sources.json](../data/manifests/sources.json). It was
reviewed on 2026-12-01. Access currently requires an MVLogin through MVTec's
official download process. No dataset archive, image, mask, or generated visual
artifact is tracked in this repository.

## Provenance and split policy

- Preserve MVTec's original train/test partition. Train images must not leak into
  evaluation, and test labels/masks are restricted to evaluation-only storage.
- `scripts/prepare_mvtec_manifest.py` hashes locally acquired images and emits an
  ignored private provenance manifest. It uses opaque `asset_id` values rather
  than filenames in downstream integrations.
- The `L-A -> bottle`, `L-B -> cable`, `L-C -> metal_nut` mapping in
  [factory_v1.yaml](../configs/datasets/factory_v1.yaml) is fictional and is only
  a consistent simulation convention.

## Known limitations and intended use

MVTec AD is a benchmark, not a live production dataset. Its class balance and
defect types do not estimate a factory's population defect rate. The first D0
implementation does not run vision inference or claim a defect-detection metric.
The offline test fixtures remain synthetic and are labelled as such; they do not
substitute for a benchmark result.

## Responsible use

The CC BY-NC-SA 4.0 terms require attribution and restrict commercial use. Before
any portfolio deployment or cloud upload, review the intended use and the current
licence terms. Never upload, host, or redistribute data merely because it is
available locally.
