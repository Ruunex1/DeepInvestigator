"""One fixed Bottle train-only compatibility pilot; never a test benchmark or downloader."""

from __future__ import annotations

import argparse
import cProfile
import ctypes
import hashlib
import importlib.metadata
import json
import random
import sys
import time
import tomllib
from collections import defaultdict
from pathlib import Path


def memory() -> dict[str, int | str]:
    """OS-reported available physical memory and process lifetime peak RSS/working set."""
    if sys.platform == "win32":
        from ctypes import wintypes

        class Status(ctypes.Structure):
            _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
                (name, ctypes.c_ulonglong)
                for name in (
                    "total",
                    "available",
                    "page",
                    "avail_page",
                    "virtual",
                    "avail_virtual",
                    "extended",
                )
            ]

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t)
                for name in (
                    "peak",
                    "working",
                    "pool_peak",
                    "pool",
                    "nonpool_peak",
                    "nonpool",
                    "pagefile",
                    "peak_pagefile",
                )
            ]

        status, counters = Status(), Counters()
        status.length, counters.cb = ctypes.sizeof(status), ctypes.sizeof(counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        if not kernel.GlobalMemoryStatusEx(ctypes.byref(status)) or not psapi.GetProcessMemoryInfo(
            kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            raise OSError("OS memory query failed")
        return {
            "available_bytes": status.available,
            "peak_process_bytes": counters.peak,
            "method": "GlobalMemoryStatusEx; GetProcessMemoryInfo.PeakWorkingSetSize",
        }
    import resource

    available = (
        int(
            next(
                line.split()[1]
                for line in Path("/proc/meminfo").read_text().splitlines()
                if line.startswith("MemAvailable:")
            )
        )
        * 1024
    )
    return {
        "available_bytes": available,
        "peak_process_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
        "method": "/proc/meminfo MemAvailable; getrusage.ru_maxrss (Linux KiB)",
    }


def integrity(root: Path) -> dict[str, object]:
    """Decode every selected image and mask; labels are confined to this audit."""
    import numpy as np
    from PIL import Image

    results = {}
    hashes: dict[str, list[str]] = defaultdict(list)
    for category in ("bottle", "cable", "metal_nut"):
        base = root / category
        expected, actual = set(), set((base / "ground_truth").glob("*/*.png"))
        errors, decoded = [], 0
        for split in ("train", "test"):
            images = sorted((base / split).glob("*/*.png"))
            if not images:
                errors.append(f"missing images: {category}/{split}")
            for path in images:
                try:
                    with Image.open(path) as image:
                        image.load()
                        size = image.size
                    decoded += 1
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                    hashes[digest].append(path.relative_to(root).as_posix())
                    if split == "test" and path.parent.name != "good":
                        mask = base / "ground_truth" / path.parent.name / (path.stem + "_mask.png")
                        expected.add(mask)
                        if mask in actual:
                            with Image.open(mask) as image:
                                image.load()
                                values = np.unique(np.asarray(image))
                                if image.size != size or image.mode != "L":
                                    errors.append(f"mask dimensions/mode: {mask.relative_to(root)}")
                                if not set(values.tolist()) <= {0, 255} or 255 not in values:
                                    errors.append(
                                        f"mask not nonempty binary 0/255: {mask.relative_to(root)}"
                                    )
                except (OSError, ValueError) as error:
                    errors.append(f"{path.relative_to(root)}: {error}")
        # Decode orphan masks too, while reporting them separately.
        for path in actual - expected:
            try:
                with Image.open(path) as image:
                    image.load()
            except OSError as error:
                errors.append(f"orphan mask decode: {error}")
        results[category] = {
            "decoded_images": decoded,
            "masks": len(actual),
            "missing_masks": sorted(str(p.relative_to(root)) for p in expected - actual),
            "orphan_masks": sorted(str(p.relative_to(root)) for p in actual - expected),
            "errors": errors,
        }
    duplicates = [
        paths
        for paths in hashes.values()
        if any("/train/" in p for p in paths) and any("/test/" in p for p in paths)
    ]
    return {
        "categories": results,
        "cross_split_sha256_duplicates": duplicates,
        "passed": not duplicates
        and all(
            not (r["errors"] or r["missing_masks"] or r["orphan_masks"]) for r in results.values()
        ),
    }


def runtime(lock_path: Path) -> dict[str, object]:
    import torch
    import torchvision

    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    versions = {}
    for name in ("torch", "torchvision", "numpy", "pillow"):
        installed = importlib.metadata.version(name)
        locked = [p["version"] for p in lock["package"] if p["name"] == name]
        if installed not in locked:
            raise ValueError(f"{name} installed {installed} does not match lock {locked}")
        versions[name] = installed
    if torch.version.cuda is not None or not versions["torch"].endswith("+cpu"):
        raise ValueError("expected CPU-only Torch build")
    if not versions["torchvision"].endswith("+cpu"):
        raise ValueError("expected CPU-only torchvision build")
    return {
        "versions": versions,
        "python": sys.version,
        "device": "cpu",
        "torchvision_import": torchvision.__version__,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, default=Path("data/raw/mvtec_ad"))
    parser.add_argument(
        "--weights",
        type=Path,
        default=Path("data/processed/vision/model-cache/resnet18-f37072fd.pth"),
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report: dict[str, object] = {"status": "preflight"}

    def save() -> None:
        (args.output / "pilot.json").write_text(json.dumps(report, indent=2) + "\n")

    try:
        report["runtime"] = runtime(Path("uv.lock"))
        with args.weights.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if not digest.startswith("f37072fd"):
            raise ValueError("official weight SHA256 prefix mismatch")
        report["weights"] = {
            "sha256": digest,
            "bytes": args.weights.stat().st_size,
            "source": "https://download.pytorch.org/models/resnet18-f37072fd.pth",
            "verification": "official prefix f37072fd; full SHA256 is locally computed",
        }
        report["integrity"] = integrity(args.dataset_root)
        if not report["integrity"]["passed"]:
            raise ValueError("dataset integrity audit failed")
        report["pre_inference_memory"] = memory()
        if report["pre_inference_memory"]["available_bytes"] < 6 * 1024**3:
            report["status"] = "blocked_insufficient_ram_no_inference"
            save()
            print(json.dumps(report, indent=2))
            return

        import numpy as np
        import torch
        from PIL import Image

        from deepinvestigator.vision.detector import fingerprint
        from deepinvestigator.vision.patchcore import (
            PatchCoreConfig,
            PatchCoreDetector,
            local_resnet,
        )

        torch.set_num_threads(4)
        torch.use_deterministic_algorithms(True)
        paths = sorted((args.dataset_root / "bottle/train/good").glob("*.png"))
        random.Random(42).shuffle(paths)
        if len(paths) < 15:
            raise ValueError("need 15 distinct official training normals")
        fit, calibration = paths[:10], paths[10:15]

        def records(selected: list[Path]) -> list[dict[str, str]]:
            return [
                {
                    "path": p.relative_to(args.dataset_root).as_posix(),
                    "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                }
                for p in selected
            ]

        fit_id, calibration_id = fingerprint(records(fit)), fingerprint(records(calibration))
        report["splits"] = {
            "fit": records(fit),
            "calibration": records(calibration),
            "fit_fingerprint": fit_id,
            "calibration_fingerprint": calibration_id,
        }
        config = PatchCoreConfig(category="bottle", weight_sha256=digest)
        report["config"] = config.identity()
        started = time.perf_counter()
        extractor = local_resnet(args.weights, digest)
        timings = {"cold_model_load_seconds": time.perf_counter() - started}
        layer_shapes = set()

        def checked(batch):
            a, b = extractor(batch)
            assert tuple(a.shape) == (1, 128, 28, 28)
            assert tuple(b.shape) == (1, 256, 14, 14)
            layer_shapes.add((tuple(a.shape), tuple(b.shape)))
            return a, b

        detector = PatchCoreDetector(config, checked)

        def images():
            for path in fit:
                with Image.open(path) as image:
                    yield image

        profile = cProfile.Profile()
        started = time.perf_counter()
        profile.runcall(detector.fit_normal, images(), fit_split_fingerprint=fit_id)
        timings["fit_wall_seconds"] = time.perf_counter() - started
        for name in ("descriptors", "coreset", "reservoir"):
            timings[name + "_profile_cumulative_seconds"] = sum(
                entry.totaltime
                for entry in profile.getstats()
                if getattr(entry.code, "co_name", None) == name
            )
        # Unprofiled extraction measurement and explicit descriptor validation.
        with Image.open(calibration[0]) as image:
            started = time.perf_counter()
            descriptors = detector.descriptors(image)
            timings["feature_extraction_seconds"] = time.perf_counter() - started
            assert descriptors.shape == (784, 384) and bool(torch.isfinite(descriptors).all())
        started = time.perf_counter()
        scores = []
        for path in calibration:
            with Image.open(path) as image:
                scores.append(detector.predict(image).anomaly_score)
        threshold = float(np.quantile(scores, 0.95, method="higher"))
        detector.set_calibration(threshold, calibration_id)
        timings["calibration_seconds"] = time.perf_counter() - started
        latencies = []
        with Image.open(calibration[0]) as image:
            for _ in range(3):
                started = time.perf_counter()
                result = detector.predict(image)
                latencies.append(time.perf_counter() - started)
            assert len(result.anomaly_map.values) == image.height
            assert len(result.anomaly_map.values[0]) == image.width
            detector.save_bank(args.output / "bank.npz")
            restored = PatchCoreDetector(config, checked)
            restored.load_bank(args.output / "bank.npz", fit_split_fingerprint=fit_id)
            assert restored.predict(image) == result
        timings["warm_inference_seconds"] = latencies
        timings["warm_inference_median_seconds"] = float(np.median(latencies))
        report.update(
            status="passed",
            timings=timings,
            threshold=threshold,
            calibration_scores=scores,
            metadata=detector.metadata.model_dump(),
            layer_shapes=sorted(layer_shapes),
            descriptors_shape=[784, 384],
            bank_descriptors=min(config.bank_size, 10 * 784),
            bank_raw_bytes=min(config.bank_size, 10 * 784) * 384 * 4,
            bank_file_bytes=(args.output / "bank.npz").stat().st_size,
            prediction_consistency_after_reload=True,
            memory=memory(),
            measurement_notes="perf_counter wall times; fit cProfile cumulative times overlap; "
            "warm prediction excludes file decoding, includes preprocessing/map validation; "
            "process peak includes imports, integrity audit, fitting and inference",
        )
        save()
        print(json.dumps(report, indent=2))
    except Exception as error:
        report.update(status="failed", error=f"{type(error).__name__}: {error}", memory=memory())
        save()
        raise


if __name__ == "__main__":
    main()
