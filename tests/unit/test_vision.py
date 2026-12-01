from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from deepinvestigator.tools.vision import AnalyzeImageTool
from deepinvestigator.vision.service import (
    ImageBaseline,
    ImageInspectionService,
    VisionAssetCatalog,
    VisionError,
    image_level_metrics,
    plan_video_sampling,
)


def _catalog(tmp_path: Path) -> VisionAssetCatalog:
    image_path = tmp_path / "bottle" / "train" / "good" / "000.png"
    image_path.parent.mkdir(parents=True)
    Image.new("L", (4, 2), color=100).save(image_path)
    manifest = {
        "source_id": "mvtec-ad",
        "assets": [
            {
                "asset_id": "asset_000001",
                "source_id": "mvtec-ad",
                "relative_path": "bottle/train/good/000.png",
                "sha256": "a" * 64,
                "media_type": "image/png",
                "provenance": "MVTec AD",
                "source_split": "train",
                "category": "bottle",
                "defect_label": "good",
            }
        ],
    }
    manifest_path = tmp_path / "assets.private.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return VisionAssetCatalog.from_private_manifest(tmp_path, manifest_path)


def test_image_tool_returns_sanitized_structured_evidence_and_artifact(tmp_path: Path) -> None:
    service = ImageInspectionService(
        _catalog(tmp_path),
        ImageBaseline(mean_luminance=100, standard_deviation=5),
        tmp_path / "artifacts",
    )

    result = AnalyzeImageTool(service).execute({"asset_id": "asset_000001"})

    assert result.status.value == "success"
    assert result.output["prediction"] == "normal"
    assert result.output["spatial_reference"] == {
        "coordinate_system": "image_pixels",
        "x": 0,
        "y": 0,
        "width": 4,
        "height": 2,
        "description": "Whole image analyzed; this baseline does not localize defects.",
    }
    assert "good" not in json.dumps(result.output)
    assert list((tmp_path / "artifacts").glob("vision-*.json"))


def test_image_tool_rejects_paths_and_unknown_assets(tmp_path: Path) -> None:
    tool = AnalyzeImageTool(
        ImageInspectionService(_catalog(tmp_path), ImageBaseline(100, 5), tmp_path / "artifacts")
    )

    invalid = tool.execute({"asset_id": "../../secret.png"})
    unknown = tool.execute({"asset_id": "asset_999999"})

    assert invalid.error == "Invalid tool arguments"
    assert unknown.error == "unknown visual asset"


def test_calibration_requires_reference_images(tmp_path: Path) -> None:
    with pytest.raises(VisionError, match="at least one"):
        ImageInspectionService.calibrate([])

    first, second = tmp_path / "first.png", tmp_path / "second.png"
    Image.new("L", (1, 1), color=90).save(first)
    Image.new("L", (1, 1), color=110).save(second)

    baseline = ImageInspectionService.calibrate([first, second])

    assert baseline.mean_luminance == 100
    assert baseline.standard_deviation == 10


def test_video_sampling_explicitly_limits_coverage() -> None:
    plan = plan_video_sampling(
        "clip_01", duration_seconds=3.1, frames_per_second=10, interval_seconds=1
    )

    assert [frame.timestamp_seconds for frame in plan.frames] == [0, 1, 2, 3]
    assert "Only the listed frames" in plan.coverage_note


def test_image_level_metrics_reports_denominators_and_empty_precision() -> None:
    metrics = image_level_metrics([0.1, 0.2], [False, True], threshold=0.5)

    assert metrics.true_positive == 0
    assert metrics.false_negative == 1
    assert metrics.precision is None
    assert metrics.recall == 0
