"""Evaluator-owned labels; detector boundary is a decoded image only. No implicit I/O to network."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import platform
import random
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

from PIL import Image, ImageStat

from deepinvestigator.evaluation.anomaly_metrics import (
    METRIC_VERSION,
    PixelHistogram,
    calibration_threshold,
    image_metrics,
)
from deepinvestigator.vision.detector import (
    AnomalyDetector,
    DetectionResult,
    DetectorMetadata,
    fingerprint,
)
from deepinvestigator.vision.service import ImageBaseline

CATEGORIES = ("bottle", "cable", "metal_nut")
WEIGHT_SHA256 = "f37072fd47e89c5e827621c5baffa7500819f7896bbacec160b1a16c560e07ec"


class CalibratedLuminance:
    """Evaluator calibration, including zero, without altering the historical baseline."""

    def __init__(self, base: ImageBaseline, threshold: float, calibration_id: str) -> None:
        self.base = base
        self._metadata = DetectorMetadata(
            detector_id=base.model_version,
            configuration_fingerprint=fingerprint(
                {"base": base.as_dict(), "threshold": threshold, "calibration_id": calibration_id}
            ),
            threshold=threshold,
            calibration_id=calibration_id,
        )

    @property
    def metadata(self) -> DetectorMetadata:
        return self._metadata

    def predict(self, decoded_image: Image.Image) -> DetectionResult:
        return self.base.predict(decoded_image).model_copy(update={"metadata": self.metadata})

    def as_dict(self) -> dict[str, Any]:
        return {"base": self.base.as_dict(), "decision": self.metadata.model_dump()}


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def split_normals(paths: list[str]) -> tuple[list[str], list[str]]:
    if len(paths) < 5 or len(set(paths)) != len(paths):
        raise ValueError("need >=5 unique normal training images")
    ordered = sorted(paths)
    random.Random(42).shuffle(ordered)
    count = 4 * len(ordered) // 5
    return ordered[:count], ordered[count:]


def freeze_dataset(root: Path) -> dict[str, Any]:
    manifest: dict[str, Any] = {}
    for category, expected in zip(CATEGORIES, (83, 150, 115), strict=True):
        normals = sorted(
            p.relative_to(root).as_posix() for p in (root / category / "train/good").glob("*.png")
        )
        expected_train = {"bottle": 209, "cable": 224, "metal_nut": 220}[category]
        if len(normals) != expected_train:
            raise ValueError(f"{category}: expected {expected_train} training normals")
        fit, calibration = split_normals(normals)
        tests = sorted((root / category / "test").glob("*/*.png"))
        if len(tests) != expected:
            raise ValueError(f"{category}: expected {expected} official test images")
        records = []
        for path in tests:
            label = path.parent.name != "good"
            mask = root / category / "ground_truth" / path.parent.name / (path.stem + "_mask.png")
            records.append(
                {
                    "path": path.relative_to(root).as_posix(),
                    "label": label,
                    "sha256": sha256(path),
                    "mask": mask.relative_to(root).as_posix() if label else None,
                    "mask_sha256": sha256(mask) if label else None,
                }
            )
        memberships = {
            "fit": [{"path": p, "sha256": sha256(root / p)} for p in fit],
            "calibration": [{"path": p, "sha256": sha256(root / p)} for p in calibration],
        }
        manifest[category] = {
            **memberships,
            "test": records,
            "fit_fingerprint": fingerprint(memberships["fit"]),
            "calibration_fingerprint": fingerprint(memberships["calibration"]),
        }
    return manifest


def write_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def decoded(root: Path, record: dict[str, Any], timers: dict[str, float]) -> Image.Image:
    started = time.perf_counter()
    path = root / record["path"]
    if sha256(path) != record["sha256"]:
        raise ValueError("image content changed after protocol freeze")
    with Image.open(path) as source:
        source.load()
        image = source.copy()
        image.info.clear()
    timers["decode_seconds"] += time.perf_counter() - started
    return cast(Image.Image, image)


def example_artifacts(image: Image.Image, values: Any, stem: Path) -> None:
    """Fixed score mapping, one original-coordinate float16 map + <=512px overlay."""
    np: Any = importlib.import_module("numpy")

    scores = np.asarray(values, dtype=np.float32)
    with stem.with_suffix(".npz").open("xb") as stream:
        np.savez_compressed(stream, anomaly_map=scores.astype(np.float16))
    heat = Image.fromarray((scores / (1 + scores) * 255).astype(np.uint8))
    heat.thumbnail((512, 512))
    base = image.convert("RGB")
    base.thumbnail((512, 512))
    red = Image.merge("RGB", (heat, Image.new("L", heat.size), Image.new("L", heat.size)))
    Image.blend(base, red, 0.4).save(stem.with_suffix(".png"))


def evaluate_detector(
    detector: AnomalyDetector,
    records: list[dict[str, Any]],
    root: Path,
    output: Path,
    threshold: float,
    *,
    pixel: bool,
) -> dict[str, Any]:
    """Test labels/masks accessed only AFTER predict returns. Flush every record."""
    np: Any = importlib.import_module("numpy")

    output.mkdir()
    timers = {
        "decode_seconds": 0.0,
        "artifact_write_seconds": 0.0,
        "pixel_metric_seconds": 0.0,
        "ground_truth_decode_seconds": 0.0,
    }
    histogram = PixelHistogram() if pixel else None
    scores, labels, latencies, failures = [], [], [], []
    # Predefined: lexicographically first normal and first anomalous; no score dependence.
    examples = {
        next((r["path"] for r in records if r["label"] == label), "") for label in (False, True)
    }
    with (output / "predictions.jsonl").open("x", encoding="utf-8") as stream:
        for record in records:
            image = None
            row = dict(record)
            try:
                image = decoded(root, record, timers)
                started = time.perf_counter()
                result = detector.predict(image)
                latency = time.perf_counter() - started
                score = result.anomaly_score
                if not math.isfinite(score) or score < 0:
                    raise ValueError("invalid score")
                latencies.append(latency)
                scores.append(score)
                labels.append(record["label"])
                row = {
                    **record,
                    "raw_score": score,
                    "prediction": score >= threshold,
                    "metadata": result.metadata.model_dump(),
                    "prediction_seconds": latency,
                    "status": "completed",
                }
                if histogram is not None:
                    if result.anomaly_map is None:
                        raise ValueError("missing spatial anomaly map")
                    mask = np.zeros((image.height, image.width), dtype=np.bool_)
                    if record["label"]:
                        mask_started = time.perf_counter()
                        if sha256(root / record["mask"]) != record["mask_sha256"]:
                            raise ValueError("mask changed after protocol freeze")
                        with Image.open(root / record["mask"]) as source:
                            array = np.asarray(source)
                            if source.size != image.size or not np.isin(array, [0, 255]).all():
                                raise ValueError("invalid ground truth mask")
                            mask = array > 0
                        timers["ground_truth_decode_seconds"] += time.perf_counter() - mask_started
                    started = time.perf_counter()
                    histogram.update(result.anomaly_map.values, mask)
                    timers["pixel_metric_seconds"] += time.perf_counter() - started
                    if record["path"] in examples:
                        started = time.perf_counter()
                        example_artifacts(
                            image,
                            result.anomaly_map.values,
                            output / ("example-" + fingerprint(record)[:16]),
                        )
                        timers["artifact_write_seconds"] += time.perf_counter() - started
            except Exception as error:
                row.update(status="failed", error=f"{type(error).__name__}: {error}")
                failures.append(row)
            finally:
                if image is not None:
                    image.close()
            started = time.perf_counter()
            stream.write(json.dumps(row, allow_nan=False) + "\n")
            stream.flush()
            write_json(
                output / "progress.json",
                {
                    "status": "running",
                    "processed_records": len(scores) + sum("raw_score" not in f for f in failures),
                    "expected_images": len(records),
                    "completed_image_scores": len(scores),
                    "failure_count": len(failures),
                    "pixel_images": histogram.images if histogram is not None else None,
                },
            )
            timers["artifact_write_seconds"] += time.perf_counter() - started
    return {
        "status": "partial" if failures else "completed",
        "failures": failures,
        "expected_images": len(records),
        "completed_image_scores": len(scores),
        "coverage": len(scores) / len(records) if records else None,
        "image_metrics": image_metrics(scores, labels, threshold) if scores else None,
        "pixel_metrics": histogram.result()
        if histogram is not None
        else {"status": "not_applicable"},
        "warm_prediction_p50_seconds": float(np.quantile(latencies, 0.5)) if latencies else None,
        "warm_prediction_p95_seconds": float(np.quantile(latencies, 0.95)) if latencies else None,
        **timers,
    }


def run_campaign(
    root: Path,
    weights: Path,
    output: Path,
    *,
    memory: Callable[[], dict[str, Any]],
    runtime: Callable[[], dict[str, Any]],
) -> None:
    output.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    report: dict[str, Any] = {
        "status": "preflight",
        "metric_version": METRIC_VERSION,
        "categories": {},
        "seed": 42,
        "threads": 4,
        "batch_size": 1,
        "cpu": platform.processor(),
        "logical_cpus": __import__("os").cpu_count(),
    }
    try:
        report["memory_preflight"] = memory()
        if report["memory_preflight"]["available_bytes"] < 6 * 1024**3:
            raise ValueError("require at least 6 GiB available RAM")
        report["runtime"] = runtime()
        report["installed_distributions"] = {
            d.metadata["Name"]: d.version for d in importlib.metadata.distributions()
        }
        if sha256(weights) != WEIGHT_SHA256:
            raise ValueError("official ResNet-18 local fingerprint mismatch")
        report["weight_sha256"] = WEIGHT_SHA256
        report["weight_bytes"] = weights.stat().st_size
        report["memory_measurement_scope"] = "process lifetime peak; not isolated per category"
        sources = [
            Path("uv.lock"),
            Path("pyproject.toml"),
            Path("scripts/run_anomaly_benchmark.py"),
            Path("scripts/run_vision_cpu_pilot.py"),
        ]
        sources += sorted(Path("src/deepinvestigator/vision").glob("*.py"))
        sources += [Path(__file__), Path(__file__).with_name("anomaly_metrics.py")]
        report["sources"] = {p.as_posix(): sha256(p) for p in sources}
        manifest = freeze_dataset(root)
        report["dataset_fingerprint"] = fingerprint(manifest)
        report["frozen_protocol"] = {
            "fit_count": "floor(4*N/5)",
            "initial_order": "lexicographic POSIX relative path",
            "split_rng": "independent random.Random(42).shuffle per category",
            "fit_order": "shuffled prefix; calibration shuffled suffix",
            "test_order": "lexicographic relative path",
            "score_rounding": "none",
            "quantile": "higher: sorted_scores[ceil(.95*(N-1))]",
            "prediction": "score >= threshold",
            "pixel_metric_version": METRIC_VERSION,
            "legacy_report": "preserved; not overwritten or pooled",
            "examples": "first lexicographic normal and anomalous per category",
        }
        write_json(output / "frozen-evaluator-manifest.json", manifest)
        write_json(output / "campaign.json", report)
        torch: Any = importlib.import_module("torch")

        from deepinvestigator.vision.patchcore import PatchCoreConfig, PatchCoreDetector

        torch.set_num_threads(4)
        torch.use_deterministic_algorithms(True)
        for category in CATEGORIES:
            category_started = time.perf_counter()
            if memory()["available_bytes"] < 6 * 1024**3:
                raise ValueError("category RAM gate: require 6 GiB")
            spec = manifest[category]
            directory = output / category
            directory.mkdir()
            category_report: dict[str, Any] = {
                "status": "running",
                "detectors": {},
            }
            report["categories"][category] = category_report
            for name in ("luminance-zscore-v1", "resnet18-patchcore-v1"):
                timers = {"decode_seconds": 0.0}

                def images(
                    fit_records: list[dict[str, Any]] = spec["fit"],
                    decode_timers: dict[str, float] = timers,
                ) -> Iterator[Image.Image]:
                    for record in fit_records:
                        image = decoded(root, record, decode_timers)
                        try:
                            yield image
                        finally:
                            image.close()

                load_started = time.perf_counter()
                patchcore = None
                if name == "resnet18-patchcore-v1":
                    patchcore = PatchCoreDetector.from_local_weights(
                        PatchCoreConfig(category=category, weight_sha256=WEIGHT_SHA256), weights
                    )
                load_seconds = time.perf_counter() - load_started
                fit_started = time.perf_counter()
                if patchcore is None:
                    values = [
                        float(ImageStat.Stat(image.convert("L")).mean[0]) for image in images()
                    ]
                    mean = sum(values) / len(values)
                    std = max((sum((v - mean) ** 2 for v in values) / len(values)) ** 0.5, 1e-6)
                    detector: Any = ImageBaseline(mean, std)
                else:
                    detector = patchcore
                    detector.fit_normal(images(), fit_split_fingerprint=spec["fit_fingerprint"])
                fit_seconds = time.perf_counter() - fit_started
                fit_decode_seconds = timers["decode_seconds"]
                calibration_started = time.perf_counter()
                calibration = []
                for record in spec["calibration"]:
                    with decoded(root, record, timers) as image:
                        calibration.append(
                            {**record, "raw_score": detector.predict(image).anomaly_score}
                        )
                threshold = calibration_threshold([r["raw_score"] for r in calibration])
                if patchcore is None:
                    detector = CalibratedLuminance(
                        detector, threshold, spec["calibration_fingerprint"]
                    )
                else:
                    detector.set_calibration(threshold, spec["calibration_fingerprint"])
                calibration_seconds = time.perf_counter() - calibration_started
                calibration_decode_seconds = timers["decode_seconds"] - fit_decode_seconds
                # Final configuration/threshold frozen on disk before ANY test prediction.
                frozen = {
                    "metadata": detector.metadata.model_dump(),
                    "threshold": threshold,
                    "calibration": calibration,
                    "fit_fingerprint": spec["fit_fingerprint"],
                    "calibration_fingerprint": spec["calibration_fingerprint"],
                    "config": patchcore.config.identity() if patchcore else detector.as_dict(),
                }
                write_started = time.perf_counter()
                write_json(directory / (name + "-frozen.json"), frozen)
                if patchcore is not None:
                    patchcore.save_bank(directory / "bank.npz")
                bank_write_seconds = time.perf_counter() - write_started
                # Untimed warm-up on a calibration normal, never on a test image.
                with decoded(root, spec["calibration"][0], timers) as image:
                    detector.predict(image)
                report["active_evaluation"] = {
                    "category": category,
                    "detector": name,
                    "predictions": str(
                        (directory / name / "predictions.jsonl").relative_to(output)
                    ),
                }
                write_json(output / "campaign.json", report)
                result = evaluate_detector(
                    detector,
                    spec["test"],
                    root,
                    directory / name,
                    threshold,
                    pixel=patchcore is not None,
                )
                result.update(
                    model_loading_seconds=load_seconds,
                    fit_seconds=fit_seconds,
                    fit_seconds_excluding_decode=fit_seconds - fit_decode_seconds,
                    calibration_seconds=calibration_seconds,
                    calibration_seconds_excluding_decode=calibration_seconds
                    - calibration_decode_seconds,
                    fit_calibration_decode_seconds=timers["decode_seconds"],
                    bank_write_seconds=bank_write_seconds,
                    memory=memory(),
                    bank_descriptors=min(5000, len(spec["fit"]) * 784) if patchcore else 0,
                    bank_raw_bytes=min(5000, len(spec["fit"]) * 784) * 384 * 4 if patchcore else 0,
                    bank_file_bytes=(directory / "bank.npz").stat().st_size if patchcore else 0,
                )
                category_report["detectors"][name] = result
                write_json(output / "campaign.json", report)
                del detector, patchcore
            category_report.update(
                status=(
                    "completed"
                    if all(
                        d["status"] == "completed" for d in category_report["detectors"].values()
                    )
                    else "partial"
                ),
                end_to_end_seconds=time.perf_counter() - category_started,
            )
        report["macro_averages"] = {}
        for name in ("luminance-zscore-v1", "resnet18-patchcore-v1"):
            metrics = [v["detectors"][name]["image_metrics"] for v in report["categories"].values()]
            report["macro_averages"][name] = {}
            for metric in ("auroc", "average_precision", "precision", "recall", "f1"):
                valid = [m[metric] for m in metrics if m is not None and m[metric] is not None]
                report["macro_averages"][name][metric] = {
                    "value": sum(valid) / len(valid) if valid else None,
                    "available_categories": len(valid),
                }
        report["pixel_macro_averages"] = {}
        for metric in ("pixel_auroc_hist4096", "aupro_fpr_0_0_3_hist4096"):
            valid = [
                c["detectors"]["resnet18-patchcore-v1"]["pixel_metrics"][metric]
                for c in report["categories"].values()
            ]
            present = [v for v in valid if v is not None]
            report["pixel_macro_averages"][metric] = {
                "value": sum(present) / len(present) if present else None,
                "available_categories": len(present),
            }
        report["status"] = (
            "partial"
            if any(
                d["status"] != "completed"
                for c in report["categories"].values()
                for d in c["detectors"].values()
            )
            else "completed"
        )
    except BaseException as error:
        report.update(status="failed", error=f"{type(error).__name__}: {error}")
        raise
    finally:
        report["campaign_seconds"] = time.perf_counter() - started
        report["memory_final"] = memory()
        write_json(output / "campaign.json", report)
