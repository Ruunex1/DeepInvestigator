"""Typed, sanitized contracts for multimodal evidence."""

from pydantic import BaseModel, Field


class SpatialReference(BaseModel):
    """A pixel rectangle with an explicit coordinate system."""

    coordinate_system: str = "image_pixels"
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    description: str


class ImageObservation(BaseModel):
    """A bounded image-analysis result; it never contains image bytes or labels."""

    asset_id: str
    evidence_id: str
    prediction: str
    anomaly_score: float = Field(ge=0)
    confidence: float = Field(ge=0, le=1)
    model_version: str
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    spatial_reference: SpatialReference
    limitations: list[str] = Field(default_factory=list)


class VideoFrameReference(BaseModel):
    """A frame selected for inspection from a bounded video sampling plan."""

    frame_index: int = Field(ge=0)
    timestamp_seconds: float = Field(ge=0)


class VideoSamplingPlan(BaseModel):
    """The exact frames a future video decoder must inspect."""

    video_id: str
    duration_seconds: float = Field(gt=0)
    frames_per_second: float = Field(gt=0)
    interval_seconds: float = Field(gt=0)
    frames: list[VideoFrameReference] = Field(min_length=1)
    coverage_note: str


class BinaryClassificationMetrics(BaseModel):
    """Image-level evaluation metrics with their denominators preserved."""

    threshold: float = Field(ge=0)
    true_positive: int = Field(ge=0)
    false_positive: int = Field(ge=0)
    true_negative: int = Field(ge=0)
    false_negative: int = Field(ge=0)
    precision: float | None = Field(default=None, ge=0, le=1)
    recall: float | None = Field(default=None, ge=0, le=1)
