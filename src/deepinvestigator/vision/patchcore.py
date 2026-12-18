"""Bounded CPU PatchCore-style variant. No network calls, even during construction."""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Protocol

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from deepinvestigator.torch_runtime import configure_cpu_torch
from deepinvestigator.vision.detector import (
    AnomalyMap,
    DetectionResult,
    DetectorMetadata,
    fingerprint,
)


class PatchCoreConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    category: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    weight_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reservoir_size: int = Field(default=10000, ge=1, le=10000)
    bank_size: int = Field(default=5000, ge=1, le=5000)
    query_chunk: int = Field(default=128, ge=1, le=128)
    bank_chunk: int = Field(default=1024, ge=1, le=1024)

    def identity(self) -> dict[str, object]:
        return {
            **self.model_dump(),
            "algorithm": "resnet18-patchcore-v1",
            "seed": 42,
            "threads": 4,
            "resolution": 224,
            "layers": ["layer2", "layer3"],
            "aggregation": "avg3-pad1",
            "projection": 128,
            "dimensions": 384,
            "image_score": "max-1nn",
            "map": "bilinear-no-smoothing",
        }


class FeatureExtractor(Protocol):
    def __call__(self, batch: Any) -> tuple[Any, Any]: ...


def dependencies() -> tuple[Any, Any]:
    try:
        np: Any = importlib.import_module("numpy")
        torch: Any = importlib.import_module("torch")
    except ImportError as error:
        raise ValueError("PatchCore requires the optional vision dependencies") from error
    return torch, np


def validate_matrix(values: Any, *, limit: int = 10000) -> None:
    torch, _ = dependencies()
    if (
        not isinstance(values, torch.Tensor)
        or values.device.type != "cpu"
        or values.dtype != torch.float32
        or values.ndim != 2
        or not 1 <= values.shape[0] <= limit
        or values.shape[1] != 384
        or not bool(torch.isfinite(values).all())
    ):
        raise ValueError("expected finite CPU float32 Nx384 descriptors within bounds")


def aggregate_features(layer2: Any, layer3: Any) -> Any:
    torch, _ = dependencies()
    for value, channels, side in ((layer2, 128, 28), (layer3, 256, 14)):
        if (
            value.shape != (1, channels, side, side)
            or value.device.type != "cpu"
            or value.dtype != torch.float32
            or not bool(torch.isfinite(value).all())
        ):
            raise ValueError("invalid feature shape, dtype, device or values")
    f = torch.nn.functional
    a = f.avg_pool2d(layer2, 3, stride=1, padding=1)
    b = f.interpolate(
        f.avg_pool2d(layer3, 3, stride=1, padding=1),
        size=(28, 28),
        mode="bilinear",
        align_corners=False,
    )
    return torch.cat((a, b), dim=1).permute(0, 2, 3, 1).reshape(784, 384)


def reservoir(descriptors: Iterable[Any], capacity: int) -> Any:
    """Algorithm R, retaining at most capacity descriptors and one input image."""
    if not 1 <= capacity <= 10000:
        raise ValueError("invalid reservoir capacity")
    torch, _ = dependencies()
    generator = torch.Generator().manual_seed(42)
    bank = torch.empty((capacity, 384), dtype=torch.float32)
    seen = 0
    for batch in descriptors:
        validate_matrix(batch, limit=784)
        for row in batch:
            index = (
                seen
                if seen < capacity
                else int(torch.randint(seen + 1, (1,), generator=generator).item())
            )
            if index < capacity:
                bank[index].copy_(row.detach())
            seen += 1
    if not seen:
        raise ValueError("empty normal fit split")
    return bank[: min(seen, capacity)].clone()


def coreset(candidates: Any, count: int) -> Any:
    validate_matrix(candidates)
    if not 1 <= count <= min(5000, len(candidates)):
        raise ValueError("invalid coreset size")
    torch, _ = dependencies()
    generator = torch.Generator().manual_seed(42)
    projection = torch.randn((384, 128), generator=generator) / math.sqrt(128)
    projected = candidates @ projection
    if not bool(torch.isfinite(projected).all()):
        raise ValueError("nonfinite projected descriptors")
    selected = torch.zeros(len(candidates), dtype=torch.bool)
    distances = torch.full((len(candidates),), float("inf"))
    index = int(torch.randint(len(candidates), (1,), generator=generator).item())
    indices = []
    for _ in range(count):
        indices.append(index)
        selected[index] = True
        # O(N*128) scratch, never an NxN matrix. At most 5000 iterations.
        distance = ((projected - projected[index]) ** 2).sum(dim=1)
        distances = torch.minimum(distances, distance)
        distances[selected] = -1
        index = int(distances.argmax().item())
    return candidates[indices].clone()


def nearest_distances(query: Any, bank: Any, config: PatchCoreConfig) -> Any:
    validate_matrix(query, limit=784)
    validate_matrix(bank, limit=5000)
    torch, _ = dependencies()
    pieces = []
    for q in query.split(config.query_chunk):
        best = torch.full((len(q),), float("inf"))
        for b in bank.split(config.bank_chunk):
            distances = torch.cdist(q, b, p=2, compute_mode="donot_use_mm_for_euclid_dist")
            best = torch.minimum(best, distances.min(dim=1).values)
        pieces.append(best)
    result = torch.cat(pieces)
    if not bool(torch.isfinite(result).all()):
        raise ValueError("nonfinite nearest-neighbor distances")
    return result


def local_resnet(weights: Path, expected_sha256: str) -> FeatureExtractor:
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("a full trusted weight SHA256 is required")
    try:
        with weights.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError as error:
        raise ValueError("local weights unavailable") from error
    if digest != expected_sha256:
        raise ValueError("weight SHA256 mismatch")
    torch, _ = dependencies()
    configure_cpu_torch(torch, threads=4)
    try:
        resnet18 = importlib.import_module("torchvision.models").resnet18
    except (ImportError, RuntimeError, OSError) as error:
        raise ValueError("compatible optional torchvision CPU build required") from error
    try:
        # No weights enum: never invokes torchvision's downloader.
        with torch.random.fork_rng(devices=[]):
            model = resnet18(weights=None)
        model.load_state_dict(
            torch.load(weights, map_location="cpu", weights_only=True), strict=True
        )
    except Exception as error:
        raise ValueError("invalid ResNet-18 state dictionary") from error
    model.eval().requires_grad_(False)

    def extract(batch: Any) -> tuple[Any, Any]:
        x = model.maxpool(model.relu(model.bn1(model.conv1(batch))))
        x = model.layer1(x)
        a = model.layer2(x)
        return a, model.layer3(a)

    return extract


class PatchCoreDetector:
    def __init__(self, config: PatchCoreConfig, extractor: FeatureExtractor) -> None:
        self.config = config
        self._extractor = extractor
        self._bank: Any = None
        self._fit_fingerprint: str | None = None
        self._threshold: float | None = None
        self._calibration_id: str | None = None

    @classmethod
    def from_local_weights(cls, config: PatchCoreConfig, weights: Path) -> PatchCoreDetector:
        return cls(config, local_resnet(weights, config.weight_sha256))

    @property
    def metadata(self) -> DetectorMetadata:
        return DetectorMetadata(
            detector_id="resnet18-patchcore-v1",
            configuration_fingerprint=fingerprint(
                {
                    "config": self.config.identity(),
                    "fit": self._fit_fingerprint,
                    "calibration": self._calibration_id,
                    "threshold": self._threshold,
                }
            ),
            threshold=self._threshold,
            calibration_id=self._calibration_id,
        )

    def descriptors(self, image: Image.Image) -> Any:
        if image.width * image.height > 4_000_000 or min(image.size) <= 0:
            raise ValueError("image exceeds bounded map allocation")
        torch, np = dependencies()
        # Explicit opt-in runtime policy, never on module import.
        configure_cpu_torch(torch, threads=4)
        array = (
            np.array(
                image.convert("RGB").resize((224, 224), Image.Resampling.BILINEAR), dtype=np.float32
            )
            / 255.0
        )
        batch = torch.from_numpy(array).permute(2, 0, 1).unsqueeze(0)
        mean = torch.tensor([0.485, 0.456, 0.406]).reshape(1, 3, 1, 1)
        std = torch.tensor([0.229, 0.224, 0.225]).reshape(1, 3, 1, 1)
        with torch.inference_mode():
            return aggregate_features(*self._extractor((batch - mean) / std))

    def fit_normal(self, images: Iterable[Image.Image], *, fit_split_fingerprint: str) -> None:
        """Caller supplies ONLY approved training normals; never test data or labels."""
        if not re.fullmatch(r"[0-9a-f]{64}", fit_split_fingerprint):
            raise ValueError("invalid fit split fingerprint")
        torch, _ = dependencies()
        configure_cpu_torch(torch, threads=4)
        with torch.inference_mode():
            candidates = reservoir(
                (self.descriptors(image) for image in images), self.config.reservoir_size
            )
            bank = coreset(candidates, min(self.config.bank_size, len(candidates)))
        self._bank = bank
        self._fit_fingerprint = fit_split_fingerprint
        self._threshold = self._calibration_id = None

    def set_calibration(self, threshold: float, calibration_id: str) -> None:
        if not math.isfinite(threshold) or threshold < 0 or not calibration_id:
            raise ValueError("invalid calibration")
        if self._bank is None:
            raise ValueError("fit a normal bank before calibration")
        self._threshold, self._calibration_id = threshold, calibration_id

    def predict(self, decoded_image: Image.Image) -> DetectionResult:
        if self._bank is None:
            raise ValueError("empty bank: fit or load before prediction")
        torch, _ = dependencies()
        with torch.inference_mode():
            scores = nearest_distances(self.descriptors(decoded_image), self._bank, self.config)
            mapped = torch.nn.functional.interpolate(
                scores.reshape(1, 1, 28, 28),
                size=(decoded_image.height, decoded_image.width),
                mode="bilinear",
                align_corners=False,
            )[0, 0]
        return DetectionResult(
            metadata=self.metadata,
            anomaly_score=float(scores.max()),
            image_width=decoded_image.width,
            image_height=decoded_image.height,
            anomaly_map=AnomalyMap(values=mapped.tolist()),
            limitations=[
                "PatchCore-style ResNet-18 variant; no canonical score reweighting.",
                "Distances are not calibrated probabilities or defect diagnoses.",
                "224x224 resize may lose small defects; map is interpolated, not segmentation.",
            ],
        )

    def save_bank(self, path: Path) -> None:
        validate_matrix(self._bank, limit=5000)
        _, np = dependencies()
        metadata = {
            "config": self.config.identity(),
            "fit": self._fit_fingerprint,
            "threshold": self._threshold,
            "calibration": self._calibration_id,
        }
        # Exclusive creation preserves historical artifacts; JSON + numeric NPY, no pickle.
        with path.open("xb") as stream:
            np.savez(stream, bank=self._bank.numpy(), metadata=np.array(json.dumps(metadata)))

    def load_bank(self, path: Path, *, fit_split_fingerprint: str) -> None:
        import zipfile

        torch, np = dependencies()
        if not re.fullmatch(r"[0-9a-f]{64}", fit_split_fingerprint):
            raise ValueError("invalid fit split fingerprint")
        try:
            if path.stat().st_size > 8_000_000:
                raise ValueError("oversized bank")
            with zipfile.ZipFile(path) as archive:
                if sorted(archive.namelist()) != ["bank.npy", "metadata.npy"] or any(
                    i.file_size > 8_000_000 for i in archive.infolist()
                ):
                    raise ValueError("invalid bank archive")
                # Check NPY headers before numpy can allocate from untrusted shapes.
                for name in archive.namelist():
                    with archive.open(name) as member:
                        version = np.lib.format.read_magic(member)
                        if version != (1, 0):
                            raise ValueError("unsupported bank NPY version")
                        shape, _, dtype = np.lib.format.read_array_header_1_0(member)
                        if name == "bank.npy":
                            if (
                                len(shape) != 2
                                or not 1 <= shape[0] <= 5000
                                or shape[1] != 384
                                or dtype != np.dtype("float32")
                            ):
                                raise ValueError("invalid bank array header")
                        elif shape != () or dtype.kind != "U" or dtype.itemsize > 65536:
                            raise ValueError("invalid metadata array header")
            with np.load(path, allow_pickle=False) as archive:
                metadata = json.loads(str(archive["metadata"].item()))
                if (
                    metadata["config"] != self.config.identity()
                    or metadata["fit"] != fit_split_fingerprint
                ):
                    raise ValueError("bank configuration, weight or fit fingerprint mismatch")
                array = archive["bank"]
                if array.dtype != np.float32:
                    raise ValueError("invalid bank dtype")
                bank = torch.from_numpy(array.copy())
                validate_matrix(bank, limit=self.config.bank_size)
                threshold, calibration = metadata["threshold"], metadata["calibration"]
                if threshold is not None and (
                    isinstance(threshold, bool)
                    or not isinstance(threshold, (float, int))
                    or not math.isfinite(threshold)
                    or threshold < 0
                    or not isinstance(calibration, str)
                    or not calibration
                ):
                    raise ValueError("invalid persisted calibration")
                if threshold is None and calibration is not None:
                    raise ValueError("calibration without threshold")
        except (OSError, KeyError, TypeError, zipfile.BadZipFile) as error:
            raise ValueError("invalid bank artifact") from error
        self._bank, self._fit_fingerprint = bank, fit_split_fingerprint
        self._threshold, self._calibration_id = threshold, calibration
