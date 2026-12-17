from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin
from pydantic import ValidationError

from deepinvestigator.datasets.manifest import AssetManifestEntry
from deepinvestigator.vision.language import (
    TASK,
    FakeVisualLanguageModel,
    Task,
    VisualConfiguration,
    VisualDescription,
    VisualFailure,
    VisualLanguageService,
    VisualOperationError,
    VisualRegion,
    VisualRequest,
    VisualSuccess,
)
from deepinvestigator.vision.service import VisionAssetCatalog


def config(**changes: object) -> VisualConfiguration:
    return VisualConfiguration.model_validate(
        {
            "model_id": "fake",
            "revision": "fixture-v1",
            "weight_hashes": ("a" * 64,),
            "processor_hash": "b" * 64,
            "prompt_hash": "c" * 64,
            "generation_hash": "d" * 64,
            "runtime_hash": "e" * 64,
            **changes,
        }
    )


def payload(**changes: object) -> str:
    return json.dumps(
        {
            "status": "observed",
            "description": "A red area is visible.",
            "observations": [{"text": "A red area is visible.", "uncertainty": "clear"}],
            "appearance": "visible_irregularity",
            "limitations": [],
            **changes,
        }
    )


class Adapter:
    def __init__(self, output: str = payload(), error: Exception | None = None) -> None:
        self.output = output
        self.error = error
        self.calls = 0

    def describe(self, image: Image.Image, task: Task) -> str:
        self.calls += 1
        assert image.mode == "RGB" and image.info == {}
        assert not getattr(image, "filename", None)
        assert not image.getexif()
        assert task == TASK
        assert image.getpixel((0, 0)) == (255, 0, 0)
        if self.error:
            raise self.error
        return self.output


def catalog(tmp_path: Path) -> VisionAssetCatalog:
    path = tmp_path / "bottle/test/broken/private_label.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("label", "broken/private_label")
    Image.new("RGB", (4, 3), "red").save(path, pnginfo=metadata)
    return VisionAssetCatalog(
        tmp_path,
        [
            AssetManifestEntry(
                "asset_01",
                "mvtec-ad",
                "bottle/test/broken/private_label.png",
                "a" * 64,
                "image/png",
                "private",
                "test",
                "bottle",
                "broken",
            )
        ],
    )


def test_observation_isolation_and_identity(tmp_path: Path) -> None:
    assets = catalog(tmp_path)
    adapter = Adapter()
    request = VisualRequest(asset_id="asset_01")
    service = VisualLanguageService(assets, adapter, config())
    first = service.describe(request)
    assert isinstance(first, VisualSuccess)
    assert first == service.describe(request)
    assert "private_label" not in first.model_dump_json()
    assert "broken" not in first.model_dump_json()
    changed = VisualLanguageService(assets, adapter, config(prompt_hash="f" * 64)).describe(request)
    assert isinstance(changed, VisualSuccess)
    assert first.provenance.evidence_id != changed.provenance.evidence_id
    Image.new("RGB", (5, 3), "red").save(assets.image_path("asset_01"))
    changed_asset = service.describe(request)
    assert isinstance(changed_asset, VisualSuccess)
    assert first.provenance.evidence_id != changed_asset.provenance.evidence_id


def test_fake_abstention(tmp_path: Path) -> None:
    result = VisualLanguageService(catalog(tmp_path), FakeVisualLanguageModel(), config()).describe(
        VisualRequest(asset_id="asset_01")
    )
    assert isinstance(result, VisualSuccess)
    assert result.content.status == "abstained"
    partial = VisualDescription.model_validate_json(
        payload(
            status="partial",
            appearance="indeterminate",
            abstention_reason="Small details unclear.",
            limitations=["Resolution limited."],
        )
    )
    assert partial.status == "partial"


@pytest.mark.parametrize(
    "changes",
    [
        {"asset_id": "invented"},
        {"confidence": 0.9},
        {"model_id": "invented"},
        {"status": "abstained"},
        {"appearance": "indeterminate"},
        {"abstention_reason": "Cannot tell."},
        {"status": "partial"},
        {"description": " "},
        {"description": "x" * 1001},
        {"observations": []},
        {"observations": [{"text": "x", "uncertainty": "clear"}] * 9},
        {"observations": [{"text": "x" * 501, "uncertainty": "clear"}]},
        {"observations": [{"text": "x", "uncertainty": 0.9}]},
        {"limitations": ["x"] * 9},
        {"limitations": [" "]},
    ],
)
def test_invalid_content(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        VisualDescription.model_validate_json(payload(**changes))


@pytest.mark.parametrize(
    "changes", [{"x": -0.1}, {"width": 0.0}, {"x": 0.9}, {"height": float("nan")}, {"y": True}]
)
def test_region_bounds(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        VisualRegion.model_validate({"x": 0.0, "y": 0.0, "width": 0.5, "height": 0.5, **changes})


def test_valid_region_and_request() -> None:
    assert VisualRegion(x=0.5, y=0.0, width=0.5, height=1.0).width == 0.5
    with pytest.raises(ValidationError):
        VisualRequest(asset_id="../../label.png")


@pytest.mark.parametrize(
    "changes",
    [
        {"description": "Invented description."},
        {"observations": [{"text": "x", "uncertainty": "clear"}]},
        {"appearance": "no_visible_irregularity"},
        {"abstention_reason": None},
        {"limitations": []},
    ],
)
def test_contradictory_abstentions(changes: dict[str, object]) -> None:
    raw = json.loads(FakeVisualLanguageModel().describe(Image.new("RGB", (1, 1)), TASK))
    raw.update(changes)
    with pytest.raises(ValidationError):
        VisualDescription.model_validate_json(json.dumps(raw))


def test_configuration_bounds_change_identity(tmp_path: Path) -> None:
    assets = catalog(tmp_path)
    request = VisualRequest(asset_id="asset_01")
    first = VisualLanguageService(assets, Adapter(), config()).describe(request)
    second = VisualLanguageService(assets, Adapter(), config(), max_pixels=100).describe(request)
    assert isinstance(first, VisualSuccess) and isinstance(second, VisualSuccess)
    assert first.provenance.evidence_id != second.provenance.evidence_id


def test_animated_input_rejected(tmp_path: Path) -> None:
    assets = catalog(tmp_path)
    frame = Image.new("RGB", (4, 3), "red")
    frame.save(
        assets.image_path("asset_01"),
        format="GIF",
        save_all=True,
        append_images=[Image.new("RGB", (4, 3), "blue")],
    )
    result = VisualLanguageService(assets, Adapter(), config()).describe(
        VisualRequest(asset_id="asset_01")
    )
    assert isinstance(result, VisualFailure) and result.code == "decode_failed"


@pytest.mark.parametrize(
    ("output", "error", "code"),
    [
        ("not json", None, "invalid_output"),
        ("x" * 16001, None, "invalid_output"),
        (payload(asset_hash="invented"), None, "invalid_output"),
        ("", RuntimeError("C:/private/defect_label secret"), "inference_failed"),
        ("", VisualOperationError("timeout"), "timeout"),
        ("", MemoryError("secret"), "resource_limit"),
    ],
)
def test_sanitized_errors(tmp_path: Path, output: str, error: Exception | None, code: str) -> None:
    result = VisualLanguageService(catalog(tmp_path), Adapter(output, error), config()).describe(
        VisualRequest(asset_id="asset_01")
    )
    assert isinstance(result, VisualFailure) and result.code == code
    assert "secret" not in result.model_dump_json()
    assert "defect_label" not in result.model_dump_json()


def test_missing_corrupt_and_limits(tmp_path: Path) -> None:
    assets = catalog(tmp_path)
    adapter = Adapter()
    request = VisualRequest(asset_id="asset_01")
    for limits in ({"max_bytes": 1}, {"max_pixels": 1}):
        result = VisualLanguageService(assets, adapter, config(), **limits).describe(request)
        assert isinstance(result, VisualFailure) and result.code == "resource_limit"
    service = VisualLanguageService(assets, adapter, config())
    assert isinstance(service.describe(VisualRequest(asset_id="asset_missing")), VisualFailure)
    assets.image_path("asset_01").write_bytes(b"not an image")
    failure = service.describe(request)
    assert isinstance(failure, VisualFailure) and failure.code == "decode_failed"
    assert adapter.calls == 0


def test_default_import_without_ml() -> None:
    code = """
import sys
for name in ('torch', 'torchvision', 'transformers', 'numpy', 'num2words'):
    sys.modules[name] = None
from deepinvestigator.vision.language import FakeVisualLanguageModel
assert FakeVisualLanguageModel()
"""
    subprocess.run([sys.executable, "-c", code], check=True, capture_output=True)
