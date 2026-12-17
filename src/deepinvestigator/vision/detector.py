"""Provider-independent, non-probabilistic detector contracts."""

from __future__ import annotations

import hashlib
import json
from typing import Literal, Protocol, runtime_checkable

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator


def fingerprint(config: object) -> str:
    return hashlib.sha256(
        json.dumps(config, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


class DetectorMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)
    detector_id: str
    configuration_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    threshold: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    calibration_id: str | None = None


class AnomalyMap(BaseModel):
    """Dense original-coordinate map; values are distances, never probabilities."""

    values: list[list[float]]
    coordinate_system: Literal["original_image_pixels"] = "original_image_pixels"
    mapping: str = "bilinear resize from 28x28; align_corners=False; no crop or smoothing"

    @model_validator(mode="after")
    def validate_values(self) -> AnomalyMap:
        import math

        if not self.values or not self.values[0]:
            raise ValueError("empty anomaly map")
        width = len(self.values[0])
        if any(
            len(row) != width or any(not math.isfinite(v) or v < 0 for v in row)
            for row in self.values
        ):
            raise ValueError("invalid anomaly map")
        return self


class DetectionResult(BaseModel):
    metadata: DetectorMetadata
    anomaly_score: float = Field(ge=0, allow_inf_nan=False)
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    anomaly_map: AnomalyMap | None = None
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_map_dimensions(self) -> DetectionResult:
        if self.anomaly_map is not None and (
            len(self.anomaly_map.values) != self.image_height
            or len(self.anomaly_map.values[0]) != self.image_width
        ):
            raise ValueError("map dimensions must match original image")
        return self

    @property
    def prediction(self) -> Literal["normal", "anomalous"] | None:
        threshold = self.metadata.threshold
        if threshold is None:
            return None
        return "anomalous" if self.anomaly_score >= threshold else "normal"


@runtime_checkable
class AnomalyDetector(Protocol):
    @property
    def metadata(self) -> DetectorMetadata: ...

    def predict(self, decoded_image: Image.Image) -> DetectionResult: ...
