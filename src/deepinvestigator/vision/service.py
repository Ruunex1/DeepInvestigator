"""Local image inspection and documented video sampling without model-side file access."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageStat

from deepinvestigator.datasets.manifest import AssetManifestEntry, validate_asset_manifest
from deepinvestigator.vision.detector import DetectionResult, DetectorMetadata, fingerprint
from deepinvestigator.vision.models import (
    BinaryClassificationMetrics,
    ImageObservation,
    SpatialReference,
    VideoFrameReference,
    VideoSamplingPlan,
)

MODEL_VERSION = "luminance-zscore-v1"


class VisionError(ValueError):
    """Raised for an invalid or unavailable visual asset."""


@dataclass(frozen=True)
class ImageBaseline:
    """Calibration derived only from approved reference images."""

    mean_luminance: float
    standard_deviation: float
    anomaly_threshold: float = 3.0
    model_version: str = MODEL_VERSION

    @property
    def metadata(self) -> DetectorMetadata:
        identity = fingerprint(self.as_dict())
        return DetectorMetadata(
            detector_id=self.model_version,
            configuration_fingerprint=identity,
            threshold=self.anomaly_threshold,
            calibration_id=identity,
        )

    def predict(self, decoded_image: Image.Image) -> DetectionResult:
        luminance = float(ImageStat.Stat(decoded_image.convert("L")).mean[0])
        score = abs(luminance - self.mean_luminance) / self.standard_deviation
        return DetectionResult(
            metadata=self.metadata,
            anomaly_score=score,
            image_width=decoded_image.width,
            image_height=decoded_image.height,
            limitations=["Image-level luminance distance; no localization or probability."],
        )

    def __post_init__(self) -> None:
        if self.standard_deviation <= 0:
            raise VisionError("baseline standard_deviation must be positive")
        if self.anomaly_threshold <= 0:
            raise VisionError("baseline anomaly_threshold must be positive")

    def as_dict(self) -> dict[str, float | str]:
        return {
            "mean_luminance": self.mean_luminance,
            "standard_deviation": self.standard_deviation,
            "anomaly_threshold": self.anomaly_threshold,
            "model_version": self.model_version,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> ImageBaseline:
        return cls(
            mean_luminance=_required_float(payload, "mean_luminance"),
            standard_deviation=_required_float(payload, "standard_deviation"),
            anomaly_threshold=_optional_float(payload, "anomaly_threshold", 3.0),
            model_version=str(payload.get("model_version", MODEL_VERSION)),
        )


class VisionAssetCatalog:
    """Resolves opaque asset IDs without returning original paths or labels."""

    def __init__(self, dataset_root: Path, entries: list[AssetManifestEntry]) -> None:
        self._dataset_root = dataset_root.resolve()
        self._entries = {entry.asset_id: entry for entry in entries}

    @classmethod
    def from_private_manifest(cls, dataset_root: Path, manifest_path: Path) -> VisionAssetCatalog:
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            entries = validate_asset_manifest(payload)
        except (OSError, json.JSONDecodeError, ValueError) as error:
            raise VisionError("private asset manifest is invalid") from error
        return cls(dataset_root, entries)

    def image_path(self, asset_id: str) -> Path:
        entry = self._entries.get(asset_id)
        if entry is None:
            raise VisionError("unknown visual asset")
        candidate = (self._dataset_root / entry.relative_path).resolve()
        if self._dataset_root not in candidate.parents or not candidate.is_file():
            raise VisionError("visual asset is unavailable")
        return candidate

    def inspection_bytes(self, asset_id: str, category: str) -> bytes:
        """Resolve only catalog identities and verify category/content before inspection."""
        entry = self._entries.get(asset_id)
        if entry is None or entry.category != category:
            raise VisionError("Unknown or incompatible visual asset")
        path = self.image_path(asset_id)
        with path.open("rb") as stream:
            content = stream.read(20_000_001)
        if len(content) > 20_000_000 or hashlib.sha256(content).hexdigest() != entry.sha256:
            raise VisionError("Invalid visual content identity")
        return content


class ImageInspectionService:
    """Computes a transparent image-level baseline and writes artifacts outside prompts."""

    def __init__(
        self,
        catalog: VisionAssetCatalog,
        baseline: ImageBaseline,
        artifact_directory: Path,
    ) -> None:
        self._catalog = catalog
        self._baseline = baseline
        self._artifact_directory = artifact_directory

    def analyze(self, asset_id: str) -> ImageObservation:
        path = self._catalog.image_path(asset_id)
        try:
            with Image.open(path) as image:
                result = self._baseline.predict(image)
                width, height = result.image_width, result.image_height
        except OSError as error:
            raise VisionError("visual asset could not be decoded") from error
        score = result.anomaly_score
        prediction = "anomalous" if score >= self._baseline.anomaly_threshold else "normal"
        observation = ImageObservation(
            asset_id=asset_id,
            evidence_id=self._evidence_id(asset_id, path),
            prediction=prediction,
            anomaly_score=round(score, 6),
            confidence=round(min(0.99, 0.5 + score / (2 * self._baseline.anomaly_threshold)), 6),
            model_version=self._baseline.model_version,
            image_width=width,
            image_height=height,
            spatial_reference=SpatialReference(
                x=0,
                y=0,
                width=width,
                height=height,
                description="Whole image analyzed; this baseline does not localize defects.",
            ),
            limitations=[
                "Prediction is an image-level luminance baseline, not a defect diagnosis.",
                "Confidence expresses distance from the calibration distribution, not probability.",
            ],
        )
        self._write_artifact(observation)
        return observation

    @staticmethod
    def calibrate(paths: list[Path], *, anomaly_threshold: float = 3.0) -> ImageBaseline:
        if not paths:
            raise VisionError("at least one reference image is required")
        values: list[float] = []
        for path in paths:
            try:
                with Image.open(path) as image:
                    values.append(float(ImageStat.Stat(image.convert("L")).mean[0]))
            except OSError as error:
                raise VisionError("reference image could not be decoded") from error
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        return ImageBaseline(mean, max(variance**0.5, 1e-6), anomaly_threshold)

    def _write_artifact(self, observation: ImageObservation) -> None:
        self._artifact_directory.mkdir(parents=True, exist_ok=True)
        target = self._artifact_directory / f"{observation.evidence_id}.json"
        temporary = target.with_suffix(".tmp")
        temporary.write_text(observation.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(target)

    @staticmethod
    def _evidence_id(asset_id: str, path: Path) -> str:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        return f"vision-{asset_id}-{digest}"


def plan_video_sampling(
    video_id: str,
    *,
    duration_seconds: float,
    frames_per_second: float,
    interval_seconds: float = 1.0,
    max_frames: int = 30,
) -> VideoSamplingPlan:
    """Select exact frame timestamps; unsampled intervals are explicitly out of scope."""
    if not video_id or duration_seconds <= 0 or frames_per_second <= 0 or interval_seconds <= 0:
        raise VisionError("video metadata and interval must be positive")
    if max_frames < 1:
        raise VisionError("max_frames must be at least one")
    timestamps = [round(index * interval_seconds, 6) for index in range(max_frames)]
    timestamps = [timestamp for timestamp in timestamps if timestamp < duration_seconds]
    final_timestamp = round(max(0.0, duration_seconds - (1 / frames_per_second)), 6)
    timestamps = sorted(set(timestamps + [final_timestamp]))
    if len(timestamps) > max_frames:
        timestamps = timestamps[: max_frames - 1] + [final_timestamp]
    return VideoSamplingPlan(
        video_id=video_id,
        duration_seconds=duration_seconds,
        frames_per_second=frames_per_second,
        interval_seconds=interval_seconds,
        frames=[
            VideoFrameReference(
                frame_index=round(timestamp * frames_per_second), timestamp_seconds=timestamp
            )
            for timestamp in timestamps
        ],
        coverage_note=(
            "Only the listed frames are analyzed. No observation may be generalized to "
            "unsampled frames or intervals."
        ),
    )


def image_level_metrics(
    scores: list[float], labels: list[bool], *, threshold: float
) -> BinaryClassificationMetrics:
    """Evaluate image-level predictions while preserving zero-denominator semantics."""
    if len(scores) != len(labels) or not scores:
        raise VisionError("scores and labels must be non-empty lists of equal length")
    true_positive = false_positive = true_negative = false_negative = 0
    for score, label in zip(scores, labels, strict=True):
        predicted = score >= threshold
        if predicted and label:
            true_positive += 1
        elif predicted:
            false_positive += 1
        elif label:
            false_negative += 1
        else:
            true_negative += 1
    precision_denominator = true_positive + false_positive
    recall_denominator = true_positive + false_negative
    return BinaryClassificationMetrics(
        threshold=threshold,
        true_positive=true_positive,
        false_positive=false_positive,
        true_negative=true_negative,
        false_negative=false_negative,
        precision=(true_positive / precision_denominator) if precision_denominator else None,
        recall=(true_positive / recall_denominator) if recall_denominator else None,
    )


def _required_float(payload: dict[str, object], field: str) -> float:
    value = payload.get(field)
    if not isinstance(value, (float, int)):
        raise VisionError(f"baseline {field} must be numeric")
    return float(value)


def _optional_float(payload: dict[str, object], field: str, default: float) -> float:
    value = payload.get(field, default)
    if not isinstance(value, (float, int)):
        raise VisionError(f"baseline {field} must be numeric")
    return float(value)
