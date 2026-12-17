"""Read stored artifacts, hashes and ground truth only; never import a detector."""

import argparse
import hashlib
import json
import math
import random
from pathlib import Path


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def regions(mask):
    """Independent 8-connected row-run union counting, not campaign flood filling."""
    import numpy as np

    parents, previous = [], []

    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for row in mask:
        indices = np.flatnonzero(np.diff(np.r_[False, row, False].astype(np.int8)))
        current = []
        for start, end in zip(indices[::2], indices[1::2], strict=True):
            index = len(parents)
            parents.append(index)
            for left, right, prior in previous:
                if left <= end and right >= start:  # exclusive ends; diagonal contact allowed
                    parents[find(index)] = find(prior)
            current.append((start, end, index))
        previous = current
    return len({find(i) for i in range(len(parents))})


def metrics(rows):
    positives = [r["raw_score"] for r in rows if r["label"]]
    negatives = [r["raw_score"] for r in rows if not r["label"]]
    # Independent pairwise AUROC, and AP summed over individual positives at tied thresholds.
    auc = sum((p > n) + 0.5 * (p == n) for p in positives for n in negatives)
    auc /= len(positives) * len(negatives)
    ap = sum(
        sum(p >= score for p in positives) / sum(r["raw_score"] >= score for r in rows)
        for score in positives
    ) / len(positives)
    tp = sum(r["prediction"] and r["label"] for r in rows)
    fp = sum(r["prediction"] and not r["label"] for r in rows)
    fn, tn = len(positives) - tp, len(negatives) - fp
    return dict(
        sample_count=len(rows),
        positives=len(positives),
        negatives=len(negatives),
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        auroc=auc,
        average_precision=ap,
        precision=tp / (tp + fp) if tp + fp else None,
        recall=tp / len(positives),
        f1=2 * tp / (2 * tp + fp + fn),
    )


def audit(campaign, pilot, root):
    import numpy as np
    from PIL import Image

    report = json.loads((campaign / "campaign.json").read_text())
    manifest = json.loads((campaign / "frozen-evaluator-manifest.json").read_text())
    assert report["status"] == "completed" and identity(manifest) == report["dataset_fingerprint"]
    sources = {}
    for name, expected in report["sources"].items():
        path = Path(name)
        relative = path.resolve().relative_to(Path.cwd()).as_posix()
        sources[relative] = {"evaluated_sha256": expected, "current_sha256": digest(path)}
        sources[relative]["matches_evaluated"] = sources[relative]["current_sha256"] == expected
    output = {
        "sources": sources,
        "categories": {},
        "macro": {},
        "pooled": {},
        "dataset_fingerprint": report["dataset_fingerprint"],
        "hashes": {},
    }
    protected = set(campaign.rglob("*")) | set(pilot.rglob("*"))
    protected.add(Path("data/processed/vision/baseline_report.json"))
    protected.update(Path("data/processed/vision/artifacts").glob("*"))
    for category, spec in manifest.items():
        normals = sorted(r["path"] for r in spec["fit"] + spec["calibration"])
        random.Random(42).shuffle(normals)
        count = 4 * len(normals) // 5
        assert [r["path"] for r in spec["fit"]] == normals[:count]
        assert [r["path"] for r in spec["calibration"]] == normals[count:]
        for split in ("fit", "calibration"):
            assert identity(spec[split]) == spec[split + "_fingerprint"]
            assert all("/train/good/" in r["path"] for r in spec[split])
        for record in spec["fit"] + spec["calibration"] + spec["test"]:
            path = root / record["path"]
            assert digest(path) == record["sha256"]
            protected.add(path)
            if record.get("mask"):
                mask = root / record["mask"]
                assert digest(mask) == record["mask_sha256"]
                protected.add(mask)
        positive = negative = components = 0
        for record in spec["test"]:
            with Image.open(root / record["path"]) as image:
                total = image.width * image.height
            pixels = 0
            if record["label"]:
                with Image.open(root / record["mask"]) as image:
                    mask = np.array(image) > 0
                pixels = int(mask.sum())
                components += regions(mask)
            positive += pixels
            negative += total - pixels
        category_result = {
            "fit_fingerprint": spec["fit_fingerprint"],
            "calibration_fingerprint": spec["calibration_fingerprint"],
            "pixel_denominators": [positive, negative, components],
            "detectors": {},
        }
        for detector, recorded in report["categories"][category]["detectors"].items():
            assert recorded["status"] == "completed" and not recorded["failures"]
            frozen = json.loads((campaign / category / (detector + "-frozen.json")).read_text())
            calibration = frozen["calibration"]
            assert [{"path": r["path"], "sha256": r["sha256"]} for r in calibration] == spec[
                "calibration"
            ]
            threshold = sorted(r["raw_score"] for r in calibration)[
                math.ceil(0.95 * (len(calibration) - 1))
            ]
            assert threshold == frozen["threshold"]
            rows = [
                json.loads(s)
                for s in (campaign / category / detector / "predictions.jsonl")
                .read_text()
                .splitlines()
            ]
            assert (
                len(rows)
                == recorded["expected_images"]
                == recorded["completed_image_scores"]
                == len(spec["test"])
            )
            assert len({r["path"] for r in rows}) == len(rows)
            for row, expected in zip(rows, spec["test"], strict=True):
                assert all(row[k] == v for k, v in expected.items())
                assert row["status"] == "completed" and math.isfinite(row["raw_score"])
                assert row["prediction"] == (row["raw_score"] >= threshold)
                assert row["metadata"] == frozen["metadata"]
            recomputed = metrics(rows)
            for key, value in recomputed.items():
                expected = recorded["image_metrics"][key]
                assert (
                    value == expected
                    if value is None
                    else math.isclose(value, expected, abs_tol=1e-12)
                )
            pixel = recorded["pixel_metrics"]
            if detector.startswith("resnet"):
                assert [
                    pixel["positive_pixels"],
                    pixel["negative_pixels"],
                    pixel["regions_8connected"],
                ] == [positive, negative, components]
                assert pixel["images"] == len(rows) and pixel["bins"] == 4096
                assert pixel["normal_images_included"]
                # Only two float16 example maps exist: cannot reconstruct full raw-score histograms.
                examples = sorted((campaign / category / detector).glob("*.npz"))
                assert len(examples) == 2
                for example in examples:
                    with np.load(example, allow_pickle=False) as artifact:
                        assert np.isfinite(artifact["anomaly_map"]).all()
                with np.load(campaign / category / "bank.npz", allow_pickle=False) as bank:
                    assert bank["bank"].shape == (5000, 384) and bank["bank"].nbytes == 7680000
            category_result["detectors"][detector] = {
                "metrics": recomputed,
                "threshold": threshold,
                "configuration_fingerprint": frozen["metadata"]["configuration_fingerprint"],
            }
        output["categories"][category] = category_result
    for detector, macros in report["macro_averages"].items():
        results = [c["detectors"][detector]["metrics"] for c in output["categories"].values()]
        output["macro"][detector] = {}
        for key, expected in macros.items():
            available = [r[key] for r in results if r[key] is not None]
            value = sum(available) / len(available)
            assert math.isclose(value, expected["value"], abs_tol=1e-12)
            assert len(available) == expected["available_categories"]
            output["macro"][detector][key] = value
        output["pooled"][detector] = {
            key: sum(r[key] for r in results) for key in ("tp", "fp", "tn", "fn")
        }
    for key, expected in report["pixel_macro_averages"].items():
        value = (
            sum(
                c["detectors"]["resnet18-patchcore-v1"]["pixel_metrics"][key]
                for c in report["categories"].values()
            )
            / 3
        )
        assert math.isclose(value, expected["value"], abs_tol=1e-12)
    output["pixel_metric_verification"] = (
        "denominators and macro arithmetic independently verified; "
        "full pixel AUROC/AUPRO recorded-only"
    )
    for path in sorted(p for p in protected if p.is_file()):
        output["hashes"][path.as_posix()] = digest(path)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify-preserved", type=Path)
    args = parser.parse_args()
    if args.verify_preserved:
        hashes = json.loads(args.verify_preserved.read_text())["hashes"]
        assert all(digest(Path(path)) == expected for path, expected in hashes.items())
        print(f"Verified unchanged: {len(hashes)} protected artifact/dataset files")
        raise SystemExit(0)
    if args.output is None:
        parser.error("--output is required for a new audit")
    result = audit(
        Path("data/processed/vision/r6a4b-benchmark-v1-01"),
        Path("data/processed/vision/r6a4a-pilot-20261217-02"),
        Path("data/raw/mvtec_ad"),
    )
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps({k: v for k, v in result.items() if k != "hashes"}, indent=2))
