"""Create an ignored provenance manifest from a manually acquired MVTec AD copy."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from deepinvestigator.datasets.manifest import validate_asset_manifest

DEFAULT_CATEGORIES = ("bottle", "cable", "metal_nut")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as image_file:
        for block in iter(lambda: image_file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_manifest(dataset_root: Path, categories: tuple[str, ...]) -> dict[str, object]:
    assets: list[dict[str, str]] = []
    for category in categories:
        for source_split in ("train", "test"):
            split_root = dataset_root / category / source_split
            for image_path in sorted(split_root.glob("*/*.png")):
                relative_path = image_path.relative_to(dataset_root).as_posix()
                assets.append(
                    {
                        "asset_id": f"asset_{len(assets) + 1:06d}",
                        "source_id": "mvtec-ad",
                        "relative_path": relative_path,
                        "sha256": sha256_file(image_path),
                        "media_type": "image/png",
                        "provenance": "MVTec AD",
                        "source_split": source_split,
                        "category": category,
                        "defect_label": image_path.parent.name,
                    }
                )
    return {"source_id": "mvtec-ad", "assets": assets}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument(
        "--output", type=Path, default=Path("data/manifests/mvtec_ad_assets.private.json")
    )
    parser.add_argument(
        "--categories",
        nargs="+",
        choices=DEFAULT_CATEGORIES,
        default=list(DEFAULT_CATEGORIES),
    )
    parser.add_argument("--accept-license", action="store_true")
    arguments = parser.parse_args()
    if not arguments.accept_license:
        parser.error("Pass --accept-license only after reviewing MVTec AD's CC BY-NC-SA 4.0 terms.")
    manifest = build_manifest(arguments.dataset_root, tuple(arguments.categories))
    validate_asset_manifest(manifest)
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(manifest['assets'])} restricted provenance records to {arguments.output}")


if __name__ == "__main__":
    main()
