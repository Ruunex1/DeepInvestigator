from __future__ import annotations

import hashlib
import importlib
import socket
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PIL import Image

from deepinvestigator.vision.patchcore import (
    PatchCoreConfig,
    PatchCoreDetector,
    aggregate_features,
    coreset,
    dependencies,
    local_resnet,
    nearest_distances,
    reservoir,
)

torch = pytest.importorskip("torch")
np = pytest.importorskip("numpy")


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("network forbidden")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(torch.hub, "load_state_dict_from_url", forbidden)
    torch.set_num_threads(4)


def config(**kwargs: object) -> PatchCoreConfig:
    return PatchCoreConfig.model_validate(
        {
            "category": "bottle",
            "weight_sha256": "a" * 64,
            "bank_size": 3,
            "reservoir_size": 10,
            **kwargs,
        }
    )


def features(batch: object) -> tuple[object, object]:
    return torch.zeros(1, 128, 28, 28), torch.zeros(1, 256, 14, 14)


def test_aggregation_alignment() -> None:
    result = aggregate_features(torch.ones(1, 128, 28, 28), torch.ones(1, 256, 14, 14))
    assert result.shape == (784, 384)
    assert result[14 * 28 + 14].tolist() == [1] * 384
    assert result[0, 0].item() == pytest.approx(4 / 9)
    with pytest.raises(ValueError):
        aggregate_features(torch.zeros(1, 128, 27, 28), torch.zeros(1, 256, 14, 14))
    with pytest.raises(ValueError):
        aggregate_features(torch.full((1, 128, 28, 28), float("nan")), torch.zeros(1, 256, 14, 14))


def test_bounded_deterministic_sampling() -> None:
    values = torch.arange(80 * 384, dtype=torch.float32).reshape(80, 384)
    a = reservoir(iter(values.split(8)), 10)
    b = reservoir(iter(values.split(8)), 10)
    assert a.shape == (10, 384) and torch.equal(a, b)
    assert torch.equal(coreset(a, 4), coreset(b, 4))
    assert len(torch.unique(coreset(a, 4), dim=0)) == 4
    assert len(coreset(torch.zeros(10, 384), 10)) == 10
    for invalid in ([], [torch.empty(0, 384)], [torch.full((1, 384), float("inf"))]):
        with pytest.raises(ValueError):
            reservoir(invalid, 10)


def test_chunked_search_independent_reference() -> None:
    generator = torch.Generator().manual_seed(7)
    q, b = torch.rand(7, 384, generator=generator), torch.rand(5, 384, generator=generator)
    reference = np.sqrt(((q.numpy()[:, None] - b.numpy()[None, :]) ** 2).sum(axis=2)).min(axis=1)
    actual = nearest_distances(q, b, config(query_chunk=2, bank_chunk=2))
    np.testing.assert_allclose(actual.numpy(), reference, rtol=1e-6)
    with pytest.raises(ValueError):
        nearest_distances(q, torch.empty(0, 384), config())


def test_localization_score_and_threshold() -> None:
    detector = PatchCoreDetector(config(), features)
    image = Image.new("RGB", (56, 56))
    detector.fit_normal([image], fit_split_fingerprint="b" * 64)
    assert detector.predict(image).anomaly_score == 0

    def anomaly(batch: object) -> tuple[object, object]:
        a = torch.zeros(1, 128, 28, 28)
        a[:, :, 13:16, 13:16] = 10
        return a, torch.zeros(1, 256, 14, 14)

    detector._extractor = anomaly
    result = detector.predict(image)
    assert result.anomaly_score > 0 and result.prediction is None
    values = np.array(result.anomaly_map.values)
    y, x = np.unravel_index(values.argmax(), values.shape)
    assert 25 <= x <= 31 and 25 <= y <= 31
    detector.set_calibration(result.anomaly_score, "normal-calibration-v1")
    assert detector.predict(image).prediction == "anomalous"
    detector.set_calibration(result.anomaly_score + 1, "normal-calibration-v1")
    assert detector.predict(image).prediction == "normal"


def test_bank_roundtrip_and_rejection(tmp_path: Path) -> None:
    detector = PatchCoreDetector(config(), features)
    image = Image.new("RGB", (8, 8))
    with pytest.raises(ValueError):
        detector.predict(image)
    detector.fit_normal([image], fit_split_fingerprint="b" * 64)
    detector.set_calibration(1, "calibration-v1")
    path = tmp_path / "bank.npz"
    detector.save_bank(path)
    restored = PatchCoreDetector(config(), features)
    restored.load_bank(path, fit_split_fingerprint="b" * 64)
    assert restored.predict(image) == detector.predict(image)
    with pytest.raises(FileExistsError):
        detector.save_bank(path)
    for other in (config(category="cable"), config(weight_sha256="c" * 64), config(bank_size=2)):
        with pytest.raises(ValueError, match="mismatch"):
            PatchCoreDetector(other, features).load_bank(path, fit_split_fingerprint="b" * 64)
    with pytest.raises(ValueError, match="mismatch"):
        restored.load_bank(path, fit_split_fingerprint="c" * 64)
    bad = tmp_path / "bad.npz"
    np.savez(bad, bank=np.array([object()], dtype=object), metadata=np.array("{}"))
    with pytest.raises(ValueError):
        restored.load_bank(bad, fit_split_fingerprint="b" * 64)


def test_missing_corrupt_weights_and_dependencies(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unavailable"):
        local_resnet(tmp_path / "absent", "a" * 64)
    weights = tmp_path / "corrupt.pth"
    weights.write_bytes(b"not weights")
    with pytest.raises(ValueError, match="SHA256 mismatch"):
        local_resnet(weights, "a" * 64)
    original_import = importlib.import_module

    def missing(name: str, *args: object, **kwargs: object) -> object:
        if name.startswith("torchvision") or name == "torch":
            raise ImportError("optional dependency unavailable")
        return original_import(name, *args, **kwargs)

    with patch("deepinvestigator.vision.patchcore.importlib.import_module", side_effect=missing):
        with pytest.raises(ValueError, match="optional vision"):
            dependencies()

    def missing_vision(name: str, *args: object, **kwargs: object) -> object:
        if name.startswith("torchvision"):
            raise ImportError("optional dependency unavailable")
        return original_import(name, *args, **kwargs)

    with patch(
        "deepinvestigator.vision.patchcore.importlib.import_module", side_effect=missing_vision
    ):
        with pytest.raises(ValueError, match="torchvision"):
            local_resnet(weights, hashlib.sha256(weights.read_bytes()).hexdigest())
    with patch(
        "deepinvestigator.vision.patchcore.importlib.import_module",
        side_effect=lambda name: (
            SimpleNamespace(resnet18=lambda **kw: torch.nn.Identity())
            if name == "torchvision.models"
            else original_import(name)
        ),
    ):
        with pytest.raises(ValueError, match="state dictionary"):
            local_resnet(weights, hashlib.sha256(weights.read_bytes()).hexdigest())


def test_invalid_config_calibration_and_archive(tmp_path: Path) -> None:
    for fields in (
        {"bank_size": 5001},
        {"reservoir_size": 10001},
        {"query_chunk": 129},
        {"weight_sha256": "prefix-only"},
    ):
        with pytest.raises(ValueError):
            config(**fields)
    detector = PatchCoreDetector(config(), features)
    with pytest.raises(ValueError):
        detector.set_calibration(1, "unfitted")
    detector.fit_normal([Image.new("RGB", (2, 2))], fit_split_fingerprint="b" * 64)
    for value in (float("nan"), float("inf"), -1):
        with pytest.raises(ValueError):
            detector.set_calibration(value, "calibration")
    path = tmp_path / "broken.npz"
    path.write_bytes(b"not zip")
    with pytest.raises(ValueError):
        detector.load_bank(path, fit_split_fingerprint="b" * 64)
