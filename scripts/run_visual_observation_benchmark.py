"""Prepare private freeze/review package, explicitly run it later, or score human judgments."""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path

from deepinvestigator.datasets.manifest import AssetManifestEntry, validate_asset_manifest
from deepinvestigator.evaluation.visual_human_scoring import (
    OutputReview,
    human_metrics,
    scoring_template,
)
from deepinvestigator.evaluation.visual_observations import (
    SOURCE_FILES,
    FrozenEvaluation,
    prepare_package,
    references,
    revise_automatic_package,
    run_evaluation,
    sha,
    write_json,
)
from deepinvestigator.vision.detector import fingerprint
from deepinvestigator.vision.local_vlm import LocalVLMSettings
from deepinvestigator.vision.service import VisionAssetCatalog
from deepinvestigator.vision.vlm_worker import LocalFactory, VisualWorker

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage", choices=("prepare", "revise-auto", "revise-execution", "run", "score")
    )
    parser.add_argument("--package", type=Path, default=ROOT / "data/processed/vlm-benchmark-v1")
    parser.add_argument("--dataset-root", type=Path, default=ROOT / "data/raw/mvtec_ad")
    parser.add_argument(
        "--manifest", type=Path, default=ROOT / "data/manifests/mvtec_ad_assets.private.json"
    )
    parser.add_argument("--snapshot", type=Path, default=ROOT / "data/processed/vlm/pinned-flat")
    parser.add_argument("--references", type=Path)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--scores", type=Path)
    parser.add_argument(
        "--automatic-only",
        action="store_true",
        help="Run evaluator-only ground-truth metrics without human references",
    )
    args = parser.parse_args()
    # Images, raw outputs and annotations may only be written under this ignored tree.
    if not args.package.resolve().is_relative_to(ROOT / "data/processed"):
        parser.error("package must remain under ignored data/processed")
    if args.stage == "revise-auto":
        revise_automatic_package(ROOT, ROOT / "data/processed/vlm-benchmark-v1", args.package)
        print("Versioned automatic-only evaluation package prepared; no inference.")
        return
    if args.stage == "revise-execution":
        revise_automatic_package(
            ROOT,
            ROOT / "data/processed/vlm-benchmark-v2-auto",
            args.package,
            execution_revision=True,
        )
        print("Execution revision frozen; no inference.")
        return
    if args.stage == "prepare":
        entries = validate_asset_manifest(json.loads(args.manifest.read_text(encoding="utf-8")))
        prepare_package(
            ROOT,
            args.dataset_root,
            entries,
            ROOT / "data/processed/vlm-pilots/c2a388e686364d808db2de398955d500/result.json",
            args.package,
            args.snapshot,
        )
        print("Private sample/reference package prepared; no model loaded or inference performed.")
        return
    frozen = FrozenEvaluation.model_validate_json(
        (args.package / "sample.private.json").read_text()
    )
    identity = json.loads((args.package / "identity.json").read_text())
    if fingerprint(frozen.model_dump(mode="json")) != identity["freeze_id"]:
        raise ValueError("freeze fingerprint mismatch")
    if args.automatic_only and args.stage != "run":
        parser.error("--automatic-only is only available for run")
    if args.automatic_only and frozen.version not in (
        "visual-observations-v2-auto",
        "visual-observations-v2-auto-exec2",
    ):
        parser.error("automatic-only mode requires the versioned v2 protocol package")
    if not args.automatic_only and args.references is None:
        parser.error("--references must name completed pre-inference human annotations")
    refs = [] if args.automatic_only else references(args.references, frozen)
    if args.stage == "run":
        if any(sha(ROOT / name) != frozen.source_hashes[name] for name in SOURCE_FILES):
            raise ValueError("frozen implementation changed; do not silently reuse the experiment")
        entries = [
            AssetManifestEntry(
                a.asset_id,
                "mvtec-ad",
                a.relative_path,
                a.sha256,
                "image/png",
                "MVTec AD",
                "test",
                a.category,
                a.defect_type,
            )
            for a in frozen.assets
        ]
        catalog = VisionAssetCatalog(args.dataset_root, entries)
        if any(sha(catalog.image_path(a.asset_id)) != a.sha256 for a in frozen.assets):
            raise ValueError("frozen asset integrity mismatch")
        worker = VisualWorker(
            LocalFactory(LocalVLMSettings(snapshot=str(args.snapshot), **frozen.settings)),
            frozen.worker_limits,
        )
        output = args.package / "runs" / uuid.uuid4().hex
        run_evaluation(
            frozen,
            catalog,
            worker,
            output,
            reference_payload=None
            if args.automatic_only
            else json.loads(args.references.read_text()),
            automatic_only=args.automatic_only,
        )
        if not args.automatic_only:
            scoring_template(output, frozen, output / "references.frozen.private.json")
        print(f"Benchmark recorded at {output}; human semantic scoring not evaluated yet.")
    else:
        if args.run is None or args.scores is None:
            parser.error("score requires --run and --scores")
        data = json.loads(args.scores.read_text())
        if (
            data["freeze_id"] != identity["freeze_id"]
            or data["records_hash"] != sha(args.run / "records.private.jsonl")
            or data["references_hash"] != sha(args.references)
        ):
            raise ValueError("human score provenance mismatch")
        records = [
            json.loads(line)
            for line in (args.run / "records.private.jsonl").read_text().splitlines()
        ]
        scores = [OutputReview.model_validate_json(json.dumps(r)) for r in data["reviews"]]
        result = human_metrics(records, refs, scores)
        write_json(args.package / f"human-scores-{uuid.uuid4().hex}.private.json", result)
        print("Human judgments scored; no model used.")


if __name__ == "__main__":
    main()
