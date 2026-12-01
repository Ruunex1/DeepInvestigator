"""Validation for locally generated, restricted MVTec provenance manifests."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any


class ManifestValidationError(ValueError):
    """Raised when an asset provenance manifest is unsafe or inconsistent."""


@dataclass(frozen=True)
class AssetManifestEntry:
    """One real-image provenance record retained outside agent-facing tools."""

    asset_id: str
    source_id: str
    relative_path: str
    sha256: str
    media_type: str
    provenance: str
    source_split: str
    category: str
    defect_label: str

    def as_dict(self) -> dict[str, str]:
        return {
            "asset_id": self.asset_id,
            "source_id": self.source_id,
            "relative_path": self.relative_path,
            "sha256": self.sha256,
            "media_type": self.media_type,
            "provenance": self.provenance,
            "source_split": self.source_split,
            "category": self.category,
            "defect_label": self.defect_label,
        }


REQUIRED_FIELDS = frozenset(AssetManifestEntry.__annotations__)
ALLOWED_CATEGORIES = frozenset({"bottle", "cable", "metal_nut"})
ALLOWED_SPLITS = frozenset({"train", "test"})


def validate_asset_manifest(payload: dict[str, Any]) -> list[AssetManifestEntry]:
    """Validate an in-memory private manifest without reading image pixels."""
    if payload.get("source_id") != "mvtec-ad":
        raise ManifestValidationError("manifest source_id must be 'mvtec-ad'")
    entries = payload.get("assets")
    if not isinstance(entries, list) or not entries:
        raise ManifestValidationError("manifest assets must be a non-empty list")

    validated: list[AssetManifestEntry] = []
    asset_ids: set[str] = set()
    paths: set[str] = set()
    for raw_entry in entries:
        if not isinstance(raw_entry, dict):
            raise ManifestValidationError("each asset must be an object")
        missing = REQUIRED_FIELDS.difference(raw_entry)
        if missing:
            raise ManifestValidationError(f"asset is missing fields: {sorted(missing)}")
        entry = AssetManifestEntry(**{field: raw_entry[field] for field in REQUIRED_FIELDS})
        _validate_entry(entry)
        if entry.asset_id in asset_ids:
            raise ManifestValidationError(f"duplicate asset_id: {entry.asset_id}")
        if entry.relative_path in paths:
            raise ManifestValidationError(f"duplicate relative_path: {entry.relative_path}")
        asset_ids.add(entry.asset_id)
        paths.add(entry.relative_path)
        validated.append(entry)
    return validated


def _validate_entry(entry: AssetManifestEntry) -> None:
    if not entry.asset_id.startswith("asset_"):
        raise ManifestValidationError("asset_id must be opaque and start with 'asset_'")
    if entry.source_id != "mvtec-ad":
        raise ManifestValidationError("asset source_id must be 'mvtec-ad'")
    if entry.category not in ALLOWED_CATEGORIES:
        raise ManifestValidationError(f"unsupported MVTec category: {entry.category}")
    if entry.source_split not in ALLOWED_SPLITS:
        raise ManifestValidationError("source_split must be 'train' or 'test'")
    if entry.media_type != "image/png":
        raise ManifestValidationError("MVTec AD assets must be image/png")
    if entry.provenance != "MVTec AD":
        raise ManifestValidationError("provenance must be 'MVTec AD'")
    if len(entry.sha256) != 64 or any(
        character not in "0123456789abcdef" for character in entry.sha256
    ):
        raise ManifestValidationError("sha256 must be a lowercase 64-character hexadecimal digest")
    path = PurePosixPath(entry.relative_path)
    if path.is_absolute() or ".." in path.parts or path.suffix != ".png":
        raise ManifestValidationError("relative_path must be a safe relative PNG path")
    if path.parts[0] != entry.category or entry.source_split not in path.parts:
        raise ManifestValidationError("relative_path must match the declared category and split")
