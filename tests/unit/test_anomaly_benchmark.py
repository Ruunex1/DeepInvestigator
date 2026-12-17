"""Synthetic-only references and failure checks; no local datasets or weights."""

import json
import math
from types import SimpleNamespace

import pytest
from PIL import Image

from deepinvestigator.evaluation.anomaly_benchmark import (
    CalibratedLuminance,
    evaluate_detector,
    run_campaign,
    sha256,
    split_normals,
)
from deepinvestigator.evaluation.anomaly_metrics import (
    BINS,
    PixelHistogram,
    calibration_threshold,
    image_metrics,
)
from deepinvestigator.vision.detector import DetectionResult
from deepinvestigator.vision.service import ImageBaseline


def test_split_disjoint_rounding_and_order():
    paths = [f"train/good/{i:03}.png" for i in range(209)]
    fit, calibration = split_normals(paths)
    assert (len(fit), len(calibration)) == (167, 42)
    assert not set(fit) & set(calibration)
    assert set(fit + calibration) == set(paths)
    assert split_normals(paths[::-1]) == (fit, calibration)
    with pytest.raises(ValueError):
        split_normals(["x"] * 5)


def test_quantile_ties_and_independent_image_references():
    assert calibration_threshold([1, 2, 2, 2, 3]) == 3
    result = image_metrics([2.0, 2.0, 1.0, 0.0], [True, False, True, False], 2)
    reference = sum((p > n) + 0.5 * (p == n) for p in (2, 1) for n in (2, 0)) / 4
    assert result["auroc"] == reference
    assert result["average_precision"] == pytest.approx((0.5 + 2 / 3) / 2)
    assert (result["tp"], result["fp"], result["tn"], result["fn"]) == (1, 1, 1, 1)
    assert result["f1"] == 0.5
    empty = image_metrics([0.0], [False], 1)
    assert all(empty[k] is None for k in ("auroc", "average_precision", "precision", "f1"))
    detector = CalibratedLuminance(ImageBaseline(100, 5), 0, "constant-normal-calibration")
    assert detector.predict(Image.new("L", (1, 1), 100)).prediction == "anomalous"


@pytest.mark.parametrize("scores", [[], [math.nan], [math.inf], [-1.0]])
def test_invalid_image_inputs(scores):
    with pytest.raises(ValueError):
        calibration_threshold(scores)
    with pytest.raises(ValueError):
        image_metrics(scores, [True] * len(scores), 1)


def exact_reference(images):
    # Independent brute-force reference for these isolated one-pixel regions.
    positives, negatives = [], []
    for scores, mask in images:
        positives.extend(scores[mask].tolist())
        negatives.extend(scores[~mask].tolist())
    auc = sum((p > n) + 0.5 * (p == n) for p in positives for n in negatives)
    auc /= len(positives) * len(negatives)
    curve = [(0.0, 0.0)]
    for threshold in sorted(set(positives + negatives), reverse=True):
        curve.append(
            (
                sum(n >= threshold for n in negatives) / len(negatives),
                sum(p >= threshold for p in positives) / len(positives),
            )
        )
    area = 0.0
    for (x0, y0), (x1, y1) in zip(curve, curve[1:], strict=False):
        if x0 >= 0.3:
            break
        if x1 > x0:
            right = min(0.3, x1)
            yr = y0 + (y1 - y0) * (right - x0) / (x1 - x0)
            area += (right - x0) * (y0 + yr) / 2
    return auc, area / 0.3


def test_streaming_pixel_reference_regions_normals_and_bounds():
    np = pytest.importorskip("numpy")
    mask = np.array([[True, False, False], [False, False, True]])
    scores = np.array([[3.0, 1.0, 0.25], [0.5, 0.0, 2.0]])
    normal = np.array([[4.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
    images = [(scores, mask), (normal, np.zeros_like(mask))]
    histogram = PixelHistogram()
    for _ in range(10):
        for s, m in images:
            histogram.update(s, m)
    auc, pro = exact_reference(images)
    result = histogram.result()
    assert result["pixel_auroc_hist4096"] == pytest.approx(auc)
    assert result["aupro_fpr_0_0_3_hist4096"] == pytest.approx(pro)
    assert result["regions_8connected"] == 20 and result["negative_pixels"] == 100
    assert all(
        a.shape == (BINS,) for a in (histogram.positive, histogram.negative, histogram.region)
    )
    assert set(histogram.__dict__) == {"positive", "negative", "region", "regions", "images"}
    alone = PixelHistogram()
    alone.update(scores, mask)
    assert alone.result()["pixel_auroc_hist4096"] > result["pixel_auroc_hist4096"]


def test_pixel_diagonal_ties_and_invalid():
    np = pytest.importorskip("numpy")
    histogram = PixelHistogram()
    histogram.update(np.ones((2, 2)), np.eye(2, dtype=bool))
    result = histogram.result()
    assert result["regions_8connected"] == 1
    assert result["pixel_auroc_hist4096"] == 0.5
    assert result["aupro_fpr_0_0_3_hist4096"] == pytest.approx(0.15)
    assert PixelHistogram().result()["pixel_auroc_hist4096"] is None
    for scores, mask in (
        (np.empty((0, 0)), np.empty((0, 0), dtype=bool)),
        (np.array([[np.nan]]), np.ones((1, 1), dtype=bool)),
        (np.zeros((2, 2)), np.zeros((2, 2), dtype=int)),
    ):
        with pytest.raises(ValueError):
            histogram.update(scores, mask)


def test_region_weighting_and_histogram_approximation():
    np = pytest.importorskip("numpy")
    histogram = PixelHistogram()
    histogram.update(
        np.array([[0.2, 0.2, 1.0, 0.0, 3.0]]), np.array([[True, True, False, False, True]])
    )
    assert histogram.result()["regions_8connected"] == 2
    # Each region has equal weight despite areas 2 and 1; only second detected before FPR=.3.
    assert histogram.result()["aupro_fpr_0_0_3_hist4096"] == pytest.approx(0.5)
    # A within-bin pair is intentionally approximated as a tie rather than exact ordering.
    tied = PixelHistogram()
    tied.update(np.array([[1.00001, 1.0]]), np.array([[True, False]]))
    assert tied.result()["pixel_auroc_hist4096"] == 0.5
    with pytest.raises(ValueError):
        tied.update(np.broadcast_to(0.0, (1, 4_000_001)), np.broadcast_to(False, (1, 4_000_001)))


def test_decoded_boundary_and_partial_results(tmp_path):
    pytest.importorskip("numpy")
    records = []
    for i in range(2):
        path = tmp_path / f"secret-defect-{i}.png"
        Image.new("L", (3, 2), 100).save(path)
        records.append({"path": path.name, "sha256": sha256(path), "label": bool(i)})

    class Detector:
        metadata = ImageBaseline(100, 5).metadata
        calls = 0

        def predict(self, image):
            assert not getattr(image, "filename", None) and not image.info
            self.calls += 1
            if self.calls == 2:
                raise ValueError("synthetic outage")
            return DetectionResult(
                metadata=self.metadata, anomaly_score=0, image_width=3, image_height=2
            )

    result = evaluate_detector(Detector(), records, tmp_path, tmp_path / "out", 3, pixel=False)
    assert result["status"] == "partial" and result["coverage"] == 0.5
    assert result["pixel_metrics"]["status"] == "not_applicable"
    rows = [json.loads(s) for s in (tmp_path / "out/predictions.jsonl").read_text().splitlines()]
    assert [r["status"] for r in rows] == ["completed", "failed"]
    assert json.loads((tmp_path / "out/progress.json").read_text())["failure_count"] == 1


def test_failure_report_and_no_overwrite(tmp_path):
    output = tmp_path / "fresh"

    def memory():
        return {"available_bytes": 0, "peak_process_bytes": 0, "method": "fixture"}

    with pytest.raises(ValueError, match="6 GiB"):
        run_campaign(tmp_path, tmp_path / "absent", output, memory=memory, runtime=lambda: {})
    assert json.loads((output / "campaign.json").read_text())["status"] == "failed"
    with pytest.raises(FileExistsError):
        run_campaign(tmp_path, tmp_path / "absent", output, memory=memory, runtime=lambda: {})


def test_synthetic_campaign_label_isolation(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    import deepinvestigator.evaluation.anomaly_benchmark as benchmark
    import deepinvestigator.vision.patchcore as patchcore
    from deepinvestigator.vision.detector import AnomalyMap, fingerprint

    def record(name, value):
        path = tmp_path / name
        Image.new("L", (3, 2), value).save(path)
        return {"path": name, "sha256": sha256(path)}

    fit = [record(f"fit-{i}.png", 95 + i) for i in range(4)]
    calibration = [record("calibration.png", 110)]
    tests = [record("hidden-normal.png", 100), record("hidden-defect.png", 180)]
    mask = tmp_path / "evaluator-mask.png"
    Image.new("L", (3, 2), 255).save(mask)
    for i, row in enumerate(tests):
        row.update(label=bool(i), mask=mask.name, mask_sha256=sha256(mask))
    spec = {
        "bottle": {
            "fit": fit,
            "calibration": calibration,
            "test": tests,
            "fit_fingerprint": fingerprint(fit),
            "calibration_fingerprint": fingerprint(calibration),
        }
    }
    weights = tmp_path / "synthetic-weights"
    weights.write_bytes(b"not a real model")
    monkeypatch.setattr(benchmark, "WEIGHT_SHA256", sha256(weights))
    monkeypatch.setattr(benchmark, "CATEGORIES", ("bottle",))
    monkeypatch.setattr(benchmark, "freeze_dataset", lambda _: spec)
    monkeypatch.setitem(
        __import__("sys").modules,
        "torch",
        SimpleNamespace(
            set_num_threads=lambda _: None, use_deterministic_algorithms=lambda _: None
        ),
    )
    seen = []

    class Synthetic:
        def __init__(self, config):
            self.config = config
            self.threshold = None

        @classmethod
        def from_local_weights(cls, config, weights):
            return cls(config)

        @property
        def metadata(self):
            return ImageBaseline(100, 5, self.threshold or 3).metadata

        def fit_normal(self, images, **kwargs):
            for image in images:
                assert not getattr(image, "filename", None) and not image.info
                seen.append(image.getpixel((0, 0)))

        def predict(self, image):
            assert not getattr(image, "filename", None) and not image.info
            score = abs(image.getpixel((0, 0)) - 100) / 5
            return DetectionResult(
                metadata=self.metadata,
                anomaly_score=score,
                image_width=3,
                image_height=2,
                anomaly_map=AnomalyMap(values=[[score] * 3] * 2),
            )

        def set_calibration(self, threshold, identity):
            self.threshold = threshold

        def save_bank(self, path):
            path.write_bytes(b"synthetic bank")

    monkeypatch.setattr(patchcore, "PatchCoreDetector", Synthetic)

    def memory():
        return {"available_bytes": 8 * 1024**3, "method": "synthetic", "peak_process_bytes": 0}

    for output in (tmp_path / "first", tmp_path / "relabeled"):
        run_campaign(tmp_path, weights, output, memory=memory, runtime=lambda: {})
        for row in tests:
            row["label"] = not row["label"]
    frozen = [
        json.loads((tmp_path / name / "bottle/resnet18-patchcore-v1-frozen.json").read_text())
        for name in ("first", "relabeled")
    ]
    assert frozen[0] == frozen[1]
    assert seen == [95, 96, 97, 98] * 2
    assert json.loads((tmp_path / "first/campaign.json").read_text())["status"] == "completed"

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt("synthetic interruption")

    monkeypatch.setattr(benchmark, "evaluate_detector", interrupted)
    output = tmp_path / "interrupted"
    with pytest.raises(KeyboardInterrupt):
        run_campaign(tmp_path, weights, output, memory=memory, runtime=lambda: {})
    stopped = json.loads((output / "campaign.json").read_text())
    assert stopped["status"] == "failed" and "KeyboardInterrupt" in stopped["error"]
    assert stopped["active_evaluation"]["category"] == "bottle"
