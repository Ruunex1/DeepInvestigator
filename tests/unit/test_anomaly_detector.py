from __future__ import annotations

import math

import pytest
from PIL import Image

from deepinvestigator.vision.detector import AnomalyDetector, DetectionResult
from deepinvestigator.vision.service import ImageBaseline


def test_legacy_protocol_and_boundary() -> None:
    detector = ImageBaseline(100, 5, 3)
    assert isinstance(detector, AnomalyDetector)
    below = detector.predict(Image.new("L", (3, 2), 114))
    boundary = detector.predict(Image.new("RGB", (3, 2), (115, 115, 115)))
    assert below.prediction == "normal"
    assert boundary.prediction == "anomalous"
    assert boundary.anomaly_score == 3
    assert boundary.anomaly_map is None
    assert boundary.image_width == 3
    assert boundary.metadata == detector.metadata


@pytest.mark.parametrize("score", [math.inf, math.nan, -1])
def test_result_rejects_invalid_scores(score: float) -> None:
    with pytest.raises(ValueError):
        DetectionResult(
            metadata=ImageBaseline(100, 5).metadata,
            anomaly_score=score,
            image_width=1,
            image_height=1,
        )


def test_without_threshold_has_no_prediction() -> None:
    metadata = ImageBaseline(100, 5).metadata.model_copy(update={"threshold": None})
    assert (
        DetectionResult(
            metadata=metadata, anomaly_score=9, image_width=1, image_height=1
        ).prediction
        is None
    )
