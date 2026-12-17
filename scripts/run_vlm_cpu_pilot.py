"""Explicit, single training-normal VLM pilot. Never downloads or selects test images."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import time
import uuid
from pathlib import Path

from deepinvestigator.datasets.manifest import validate_asset_manifest
from deepinvestigator.vision.language import VisualLanguageService, VisualRequest, VisualSuccess
from deepinvestigator.vision.local_vlm import FILES, LocalVLMSettings
from deepinvestigator.vision.service import VisionAssetCatalog
from deepinvestigator.vision.vlm_worker import LocalFactory, VisualWorker, WorkerSettings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument(
        "--local-diagnostics",
        action="store_true",
        help="Retain bounded generated text only in this ignored pilot directory",
    )
    args = parser.parse_args()
    output = Path(__file__).resolve().parents[1] / "data/processed/vlm-pilots" / uuid.uuid4().hex
    output.mkdir(parents=True, exist_ok=False)
    settings = LocalVLMSettings(
        snapshot=str(args.snapshot.resolve()), retain_pilot_text=args.local_diagnostics
    )
    limits = WorkerSettings(pilot_diagnostics=args.local_diagnostics)
    worker = VisualWorker(LocalFactory(settings), limits)
    record: dict[str, object] = {
        "status": "not_started",
        "structured_output_valid": False,
        "settings": settings.model_dump(exclude={"snapshot"}),
        "worker_limits": limits.model_dump(),
        "expected_files": FILES,
        "memory_scope": "worker lifetime peak working set/RSS, not incremental model memory",
        "memory_enforcement": "sampled termination gates; no OS hard memory limit",
    }
    exit_code = 1
    cold_started: float | None = None
    try:
        record["versions"] = {
            name: importlib.metadata.version(name)
            for name in (
                "torch",
                "torchvision",
                "transformers",
                "num2words",
                "pillow",
                "safetensors",
            )
        }
        entries = validate_asset_manifest(json.loads(args.manifest.read_text(encoding="utf-8")))
        # Evaluator-side selection only; no category/path/labels sent to the adapter.
        candidates = sorted(
            (
                entry
                for entry in entries
                if entry.category == "bottle"
                and entry.source_split == "train"
                and entry.defect_label == "good"
                and Path(entry.relative_path).parts[:3] == ("bottle", "train", "good")
            ),
            key=lambda entry: entry.relative_path,
        )
        if not candidates:
            raise ValueError("no approved training normal")
        entry = candidates[0]
        catalog = VisionAssetCatalog(args.dataset_root, [entry])
        with catalog.image_path(entry.asset_id).open("rb") as stream:
            actual_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual_hash != entry.sha256:
            raise ValueError("asset integrity mismatch")
        record["asset_id"], record["asset_hash"] = entry.asset_id, actual_hash
        started = time.monotonic()
        cold_started = started
        worker.start()
        record["cold_start_end_to_end_seconds"] = time.monotonic() - started
        record["configuration"] = (
            worker.configuration.model_dump() if worker.configuration else None
        )
        assert worker.configuration is not None
        service = VisualLanguageService(catalog, worker, worker.configuration)
        started = time.monotonic()
        result = service.describe(VisualRequest(asset_id=entry.asset_id))
        record["warm_end_to_end_seconds"] = time.monotonic() - started
        record["result"] = result.model_dump(mode="json")
        record["structured_output_valid"] = isinstance(result, VisualSuccess)
        record["status"] = "completed" if isinstance(result, VisualSuccess) else result.code
        exit_code = 0 if isinstance(result, VisualSuccess) else 1
    except Exception as error:
        from deepinvestigator.vision.language import VisualOperationError

        record["status"] = error.code if isinstance(error, VisualOperationError) else "pilot_failed"
    finally:
        record["available_ram_before_loading"] = worker.available_before_load
        record["cold_load_seconds"] = worker.load_seconds if worker.load_seconds > 0 else None
        record.setdefault(
            "cold_start_end_to_end_seconds",
            time.monotonic() - cold_started if cold_started is not None else None,
        )
        record["tokens"] = worker.stats.model_dump()
        if args.local_diagnostics:
            (output / "diagnostics.private.json").write_text(
                json.dumps(
                    {
                        "reasons": worker.stats.diagnostic_reasons,
                        "eos_present": worker.stats.eos_present,
                        "raw_generated_text": worker.pilot_text,
                        "raw_text_character_cap": 8000,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        worker.close()
        record["worker_memory"] = worker.memory.model_dump() if worker.memory else None
        record["cleanup_complete"] = worker.cleaned
        (output / "result.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"Pilot status: {record['status']}; results: {output}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
