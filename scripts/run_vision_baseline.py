"""Calibrate and evaluate the M4 luminance baseline using restricted MVTec metadata."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from deepinvestigator.datasets.manifest import validate_asset_manifest
from deepinvestigator.vision.service import (
    ImageInspectionService,
    VisionAssetCatalog,
    image_level_metrics,
)


def _entries(manifest_path: Path):
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    return validate_asset_manifest(payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument(
        "--manifest", type=Path, default=Path("data/manifests/mvtec_ad_assets.private.json")
    )
    parser.add_argument("--category", choices=("bottle", "cable", "metal_nut"), required=True)
    parser.add_argument("--threshold", type=float, default=3.0)
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed/vision/baseline_report.json")
    )
    parser.add_argument("--accept-license", action="store_true")
    arguments = parser.parse_args()
    if not arguments.accept_license:
        parser.error("Pass --accept-license after reviewing MVTec AD's CC BY-NC-SA 4.0 terms.")

    entries = _entries(arguments.manifest)
    selected = [entry for entry in entries if entry.category == arguments.category]
    reference_paths = [
        arguments.dataset_root / entry.relative_path
        for entry in selected
        if entry.source_split == "train" and entry.defect_label == "good"
    ]
    baseline = ImageInspectionService.calibrate(
        reference_paths, anomaly_threshold=arguments.threshold
    )
    catalog = VisionAssetCatalog.from_private_manifest(arguments.dataset_root, arguments.manifest)
    inspection = ImageInspectionService(catalog, baseline, arguments.output.parent / "artifacts")
    scores: list[float] = []
    labels: list[bool] = []
    for entry in selected:
        if entry.source_split != "test":
            continue
        observation = inspection.analyze(entry.asset_id)
        scores.append(observation.anomaly_score)
        labels.append(entry.defect_label != "good")
    metrics = image_level_metrics(scores, labels, threshold=arguments.threshold)
    report = {
        "dataset": "MVTec AD",
        "category": arguments.category,
        "model": baseline.as_dict(),
        "evaluation_split": "official test",
        "sample_count": len(scores),
        "metrics": metrics.model_dump(mode="json"),
        "limitations": [
            "This transparent luminance baseline is not a defect-localization model.",
            (
                "The evaluation report and artifacts are local-only because they derive "
                "from restricted data."
            ),
        ],
    }
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
