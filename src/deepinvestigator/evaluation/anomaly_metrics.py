"""Frozen anomaly metrics v1: exact image ranks; bounded category pixel histograms."""

from __future__ import annotations

import importlib
import math
from array import array
from collections.abc import Sequence
from typing import Any

METRIC_VERSION = "anomaly-v1-hist4096-s_over_1_plus_s-8connected"
BINS = 4096


def calibration_threshold(scores: Sequence[float]) -> float:
    """Empirical 95th percentile: higher order statistic, ceil(.95*(n-1))."""
    if not scores or any(not math.isfinite(s) or s < 0 for s in scores):
        raise ValueError("need nonempty finite nonnegative scores")
    return sorted(scores)[math.ceil(0.95 * (len(scores) - 1))]


def image_metrics(
    scores: Sequence[float], labels: Sequence[bool], threshold: float
) -> dict[str, Any]:
    if (
        not scores
        or len(scores) != len(labels)
        or any(not math.isfinite(s) or s < 0 for s in scores)
        or any(type(label) is not bool for label in labels)
        or not math.isfinite(threshold)
        or threshold < 0
    ):
        raise ValueError("invalid image metric inputs")
    positives = sum(labels)
    negatives = len(labels) - positives
    tp = sum(s >= threshold and label for s, label in zip(scores, labels, strict=True))
    fp = sum(s >= threshold and not label for s, label in zip(scores, labels, strict=True))
    fn, tn = positives - tp, negatives - fp
    # Descending tied groups: ROC trapezoids and non-interpolated AP increments.
    groups: dict[float, list[int]] = {}
    for score, label in zip(scores, labels, strict=True):
        group = groups.setdefault(score, [0, 0])
        group[0 if label else 1] += 1
    seen_positive = seen_negative = 0
    auc_numerator = ap = 0.0
    for score in sorted(groups, reverse=True):
        p, n = groups[score]
        auc_numerator += n * (seen_positive + p / 2)
        seen_positive += p
        seen_negative += n
        if positives:
            ap += p / positives * seen_positive / (seen_positive + seen_negative)
    return {
        "sample_count": len(labels),
        "positives": positives,
        "negatives": negatives,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / positives if positives else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        "auroc": auc_numerator / (positives * negatives) if positives and negatives else None,
        "average_precision": ap if positives else None,
    }


class PixelHistogram:
    """Streaming 8-connected region PRO; memory O(one image + fixed histograms).

    All categories use identical monotonic transform s/(1+s), floor into 4096 bins.
    Within-bin ties are inseparable. No category/test-dependent range fitting.
    """

    def __init__(self) -> None:
        np: Any = importlib.import_module("numpy")

        self.positive = np.zeros(BINS, dtype=np.int64)
        self.negative = np.zeros(BINS, dtype=np.int64)
        self.region = np.zeros(BINS, dtype=np.float64)
        self.regions = self.images = 0

    def update(self, scores: Any, mask: Any) -> None:
        np: Any = importlib.import_module("numpy")

        scores, mask = np.asarray(scores), np.asarray(mask)
        if (
            scores.ndim != 2
            or scores.shape != mask.shape
            or not scores.size
            or scores.size > 4_000_000
            or mask.dtype != np.bool_
            or not np.isfinite(scores).all()
            or (scores < 0).any()
        ):
            raise ValueError("invalid pixel maps (finite scores and binary bool masks required)")
        bins = np.minimum((scores / (1.0 + scores) * BINS).astype(np.int32), BINS - 1)
        self.positive += np.bincount(bins[mask], minlength=BINS)
        self.negative += np.bincount(bins[~mask], minlength=BINS)
        visited = np.zeros(mask.shape, dtype=np.bool_)
        height, width = mask.shape
        for start in np.flatnonzero(mask):
            y, x = divmod(int(start), width)
            if visited[y, x]:
                continue
            visited[y, x] = True
            # Compact unsigned pixel indices; at most 4M entries, never all campaign maps.
            pending = array("I", [int(start)])
            counts = np.zeros(BINS, dtype=np.int64)
            area = 0
            while pending:
                y, x = divmod(pending.pop(), width)
                counts[bins[y, x]] += 1
                area += 1
                for yy in range(max(0, y - 1), min(height, y + 2)):
                    for xx in range(max(0, x - 1), min(width, x + 2)):
                        if mask[yy, xx] and not visited[yy, xx]:
                            visited[yy, xx] = True
                            pending.append(yy * width + xx)
            self.region += counts / area
            self.regions += 1
        self.images += 1

    def result(self) -> dict[str, Any]:
        np: Any = importlib.import_module("numpy")

        p, n = int(self.positive.sum()), int(self.negative.sum())
        auc = pro = None
        if p and n:
            lower_negatives = np.cumsum(self.negative) - self.negative
            auc = float((self.positive * (lower_negatives + self.negative / 2)).sum() / (p * n))
        if n and self.regions:
            fpr = np.concatenate(([0.0], np.cumsum(self.negative[::-1]) / n))
            overlap = np.concatenate(([0.0], np.cumsum(self.region[::-1]) / self.regions))
            area = 0.0
            for x0, x1, y0, y1 in zip(fpr[:-1], fpr[1:], overlap[:-1], overlap[1:], strict=True):
                if x0 >= 0.3:
                    break
                right = min(float(x1), 0.3)
                if x1 > x0:
                    yr = y0 + (y1 - y0) * (right - x0) / (x1 - x0)
                    area += (right - x0) * (y0 + yr) / 2
            pro = float(area / 0.3)
        return {
            "status": "approximate",
            "pixel_auroc_hist4096": auc,
            "aupro_fpr_0_0_3_hist4096": pro,
            "images": self.images,
            "positive_pixels": p,
            "negative_pixels": n,
            "regions_8connected": self.regions,
            "bins": BINS,
            "mapping": "floor(4096*s/(1+s)); within-bin ties",
            "normal_images_included": True,
        }
