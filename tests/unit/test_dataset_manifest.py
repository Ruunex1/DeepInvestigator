from __future__ import annotations

import pytest

from deepinvestigator.datasets.manifest import ManifestValidationError, validate_asset_manifest


def _manifest() -> dict[str, object]:
    return {
        "source_id": "mvtec-ad",
        "assets": [
            {
                "asset_id": "asset_000001",
                "source_id": "mvtec-ad",
                "relative_path": "bottle/train/good/000.png",
                "sha256": "a" * 64,
                "media_type": "image/png",
                "provenance": "MVTec AD",
                "source_split": "train",
                "category": "bottle",
                "defect_label": "good",
            }
        ],
    }


def test_validate_asset_manifest_accepts_safe_real_data_provenance() -> None:
    entries = validate_asset_manifest(_manifest())

    assert entries[0].asset_id == "asset_000001"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("asset_id", "bottle_train_good_000"),
        ("relative_path", "../bottle/train/good/000.png"),
        ("source_split", "development"),
        ("sha256", "not-a-hash"),
    ],
)
def test_validate_asset_manifest_rejects_unsafe_or_invalid_records(field: str, value: str) -> None:
    manifest = _manifest()
    assets = manifest["assets"]
    assert isinstance(assets, list)
    assets[0][field] = value

    with pytest.raises(ManifestValidationError):
        validate_asset_manifest(manifest)
