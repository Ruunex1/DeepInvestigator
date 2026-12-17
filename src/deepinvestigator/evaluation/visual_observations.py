"""Frozen visual evaluation: evaluator-owned labels/references, never model input."""

from __future__ import annotations

import hashlib
import html
import importlib.metadata
import json
import math
import random
import shutil
import time
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Protocol

from pydantic import Field

from deepinvestigator.datasets.manifest import AssetManifestEntry
from deepinvestigator.evaluation.visual_label_matching import (
    RULES,
    label_agreement_metrics,
    rules_hash,
)
from deepinvestigator.vision.detector import fingerprint
from deepinvestigator.vision.language import (
    Contract,
    VisualConfiguration,
    VisualDescription,
    VisualFailure,
    VisualLanguageService,
    VisualOperationError,
    VisualRequest,
    VisualSuccess,
)
from deepinvestigator.vision.local_vlm import (
    PROMPT,
    GenerationStats,
    LocalVLMSettings,
    generation_fingerprint,
    verify_snapshot,
)
from deepinvestigator.vision.service import VisionAssetCatalog
from deepinvestigator.vision.vlm_memory import MemorySample
from deepinvestigator.vision.vlm_worker import WorkerSettings

CATEGORIES = ("bottle", "cable", "metal_nut")
PROCEDURE = "sorted-paths; Random(42); sample-5-normal; shuffled-type-round-robin-5; shuffle-30-v1"
SOURCE_FILES = (
    "src/deepinvestigator/vision/local_vlm.py",
    "src/deepinvestigator/vision/language.py",
    "src/deepinvestigator/vision/vlm_worker.py",
    "src/deepinvestigator/vision/vlm_memory.py",
    "src/deepinvestigator/vision/service.py",
    "src/deepinvestigator/vision/detector.py",
    "src/deepinvestigator/evaluation/visual_observations.py",
    "src/deepinvestigator/evaluation/visual_human_scoring.py",
    "src/deepinvestigator/evaluation/visual_label_matching.py",
    "scripts/run_visual_observation_benchmark.py",
)


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path: Path, value: Any) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)


def select_sample(entries: list[AssetManifestEntry]) -> list[AssetManifestEntry]:
    """One fixed RNG, explicit category order and maximal feasible type coverage."""
    rng = random.Random(42)
    selected = []
    for category in CATEGORIES:
        candidates = sorted(
            (e for e in entries if e.category == category and e.source_split == "test"),
            key=lambda e: e.relative_path,
        )
        if any(
            Path(e.relative_path).parts[:3] != (category, "test", e.defect_label)
            for e in candidates
        ):
            raise ValueError("test manifest path/split mismatch")
        normal = [e for e in candidates if e.defect_label == "good"]
        groups: dict[str, list[AssetManifestEntry]] = {}
        for entry in candidates:
            if entry.defect_label != "good":
                groups.setdefault(entry.defect_label, []).append(entry)
        if len(normal) < 5 or sum(map(len, groups.values())) < 5:
            raise ValueError("insufficient test images")
        selected.extend(rng.sample(normal, 5))
        types = sorted(groups)
        rng.shuffle(types)
        for name in types:
            rng.shuffle(groups[name])
        anomalies: list[AssetManifestEntry] = []
        while len(anomalies) < 5:
            for name in types:
                if groups[name] and len(anomalies) < 5:
                    anomalies.append(groups[name].pop())
        selected.extend(anomalies)
    if len({e.asset_id for e in selected}) != 30 or len({e.sha256 for e in selected}) != 30:
        raise ValueError("duplicate selected identity/content")
    rng.shuffle(selected)
    return selected


class FrozenAsset(Contract):
    asset_id: str = Field(pattern=r"^asset_[a-zA-Z0-9_-]+$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    category: str
    anomalous: bool
    relative_path: str
    defect_type: str


class FrozenEvaluation(Contract):
    version: str = "visual-observations-v1"
    procedure: str = PROCEDURE
    seed: int = 42
    assets: tuple[FrozenAsset, ...] = Field(min_length=30, max_length=30)
    configuration: VisualConfiguration
    service_configuration_hash: str
    schema_hash: str
    settings: dict[str, Any]
    worker_limits: WorkerSettings
    pilot_hash: str
    source_hashes: dict[str, str]
    prior_exposure: str = "R6a official test exposure; not pristine project-wide held-out data"


class HumanReference(Contract):
    asset_id: str
    reviewed: bool = False
    reviewer: str = Field(default="", max_length=200)
    object_attributes: tuple[str, ...] = Field(default=(), max_length=20)
    visible_irregularities: tuple[str, ...] = Field(default=(), max_length=20)
    useful_observations: tuple[str, ...] = Field(default=(), max_length=20)
    ambiguous_unobservable: tuple[str, ...] = Field(default=(), max_length=20)
    visually_unestablishable_claims: tuple[str, ...] = Field(default=(), max_length=20)
    abstention_expected: bool | None = None


def prepare_package(
    root: Path,
    dataset: Path,
    entries: list[AssetManifestEntry],
    pilot: Path,
    output: Path,
    snapshot: Path,
) -> FrozenEvaluation:
    """Read approved pilot/configuration, copy originals, create BLANK references only."""
    record = json.loads(pilot.read_text(encoding="utf-8"))
    configuration = VisualConfiguration.model_validate_json(json.dumps(record["configuration"]))
    settings = LocalVLMSettings(snapshot=str(snapshot), **record["settings"])
    hashes = verify_snapshot(settings)
    versions = {name: importlib.metadata.version(name) for name in record["versions"]}
    if (
        record["status"] != "completed"
        or not record["tokens"]["eos_present"]
        or configuration.prompt_hash != hashlib.sha256(PROMPT.encode()).hexdigest()
        or configuration.generation_hash != generation_fingerprint(settings)
        or configuration.processor_hash
        != fingerprint({k: v for k, v in hashes.items() if k != "model.safetensors"})
        or configuration.weight_hashes != (hashes["model.safetensors"],)
        or configuration.runtime_hash != fingerprint(versions)
        or record["versions"] != versions
        or record["result"]["provenance"]["schema_hash"]
        != fingerprint(VisualDescription.model_json_schema())
    ):
        raise ValueError("successful configuration no longer matches")
    selected = select_sample(entries)
    catalog = VisionAssetCatalog(dataset, selected)
    for entry in selected:
        if sha(catalog.image_path(entry.asset_id)) != entry.sha256:
            raise ValueError("selected asset content mismatch")
    frozen = FrozenEvaluation(
        assets=tuple(
            FrozenAsset(
                asset_id=e.asset_id,
                sha256=e.sha256,
                category=e.category,
                anomalous=e.defect_label != "good",
                relative_path=e.relative_path,
                defect_type=e.defect_label,
            )
            for e in selected
        ),
        configuration=configuration,
        service_configuration_hash=record["result"]["provenance"]["configuration_hash"],
        schema_hash=record["result"]["provenance"]["schema_hash"],
        settings=record["settings"],
        worker_limits=WorkerSettings.model_validate_json(json.dumps(record["worker_limits"])),
        pilot_hash=sha(pilot),
        source_hashes={name: sha(root / name) for name in SOURCE_FILES},
    )
    output.mkdir(parents=True, exist_ok=False)
    images = output / "review/images"
    images.mkdir(parents=True)
    for entry in selected:
        shutil.copyfile(catalog.image_path(entry.asset_id), images / f"{entry.asset_id}.png")
    write_json(output / "sample.private.json", frozen.model_dump(mode="json"))
    identity = fingerprint(frozen.model_dump(mode="json"))
    write_json(
        output / "identity.json",
        {
            "freeze_id": identity,
            "sample_id": fingerprint(
                [{"asset_id": e.asset_id, "sha256": e.sha256} for e in selected]
            ),
            "configuration_id": fingerprint(configuration.model_dump(mode="json")),
        },
    )
    write_json(
        output / "review/references.template.json",
        {
            "freeze_id": identity,
            "independent_review_claimed": False,
            "references": [
                HumanReference(asset_id=e.asset_id).model_dump(mode="json") for e in selected
            ],
        },
    )
    gallery = "<!doctype html><meta charset=utf-8><title>Pre-inference image review</title>"
    gallery += "<h1>Review original pixels; no labels or model answers supplied</h1>"
    for entry in selected:
        name = html.escape(entry.asset_id)
        gallery += (
            f'<h2>{name}</h2><a href="images/{name}.png">'
            f'<img width="450" src="images/{name}.png"></a>'
        )
    (output / "review/index.html").write_text(gallery, encoding="utf-8")
    write_json(
        output / "pilot-preservation.private.json",
        {
            str(p.relative_to(root)): sha(p)
            for p in sorted((root / "data/processed/vlm-pilots").rglob("*"))
            if p.is_file()
        },
    )
    return frozen


def references(path: Path, frozen: FrozenEvaluation) -> list[HumanReference]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["freeze_id"] != fingerprint(frozen.model_dump(mode="json")):
        raise ValueError("reference freeze mismatch")
    rows = [HumanReference.model_validate_json(json.dumps(row)) for row in data["references"]]
    if (
        len(rows) != 30
        or {r.asset_id for r in rows} != {a.asset_id for a in frozen.assets}
        or any(
            not r.reviewed
            or not r.reviewer.strip()
            or not (r.object_attributes or r.ambiguous_unobservable)
            for r in rows
        )
    ):
        raise ValueError("all 30 references require actual human pre-inference review")
    return rows


def revise_automatic_package(
    root: Path, previous: Path, output: Path, *, execution_revision: bool = False
) -> FrozenEvaluation:
    """Version evaluator changes without reselection or modification of v1 artifacts."""
    old = FrozenEvaluation.model_validate_json((previous / "sample.private.json").read_text())
    parent = json.loads((previous / "identity.json").read_text())
    if fingerprint(old.model_dump(mode="json")) != parent["freeze_id"]:
        raise ValueError("parent freeze mismatch")
    if any(
        sha(root / n) != h
        for n, h in old.source_hashes.items()
        if n.startswith("src/deepinvestigator/vision/")
        and not (execution_revision and n == "src/deepinvestigator/vision/vlm_worker.py")
    ):
        raise ValueError("approved model/service sources changed")
    if execution_revision and parent["matching_rules_hash"] != rules_hash():
        raise ValueError("execution-only revision cannot change matching rules")
    updated = old.model_copy(
        update={
            "version": "visual-observations-v2-auto-exec2"
            if execution_revision
            else "visual-observations-v2-auto",
            "source_hashes": {name: sha(root / name) for name in SOURCE_FILES},
        }
    )
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "sample.private.json", updated.model_dump(mode="json"))
    write_json(
        output / "identity.json",
        {
            "freeze_id": fingerprint(updated.model_dump(mode="json")),
            "sample_id": parent["sample_id"],
            "configuration_id": parent["configuration_id"],
            "parent_freeze_id": parent["freeze_id"],
            "matching_rules_hash": rules_hash(),
        },
    )
    write_json(output / "matching-rules.json", RULES)
    # Preserve the old gallery and blank template; never manufacture completed reviews.
    (output / "review").mkdir()
    shutil.copytree(previous / "review/images", output / "review/images")
    shutil.copyfile(previous / "review/index.html", output / "review/index.html")
    write_json(
        output / "review/references.template.json",
        {
            "freeze_id": fingerprint(updated.model_dump(mode="json")),
            "independent_review_claimed": False,
            "references": [
                HumanReference(asset_id=a.asset_id).model_dump(mode="json") for a in updated.assets
            ],
        },
    )
    shutil.copyfile(
        previous / "pilot-preservation.private.json", output / "pilot-preservation.private.json"
    )
    return updated


def ratio(numerator: int | float, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    position = (len(values) - 1) * q
    lo, hi = math.floor(position), math.ceil(position)
    return values[lo] + (values[hi] - values[lo]) * (position - lo)


def automatic_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    valid = [r for r in rows if r["result"].get("content") is not None]
    decided = [r for r in valid if r["result"]["content"]["appearance"] != "indeterminate"]
    matrix = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    for row in decided:
        predicted = row["result"]["content"]["appearance"] == "visible_irregularity"
        key = ("tp" if predicted else "fn") if row["anomalous"] else ("fp" if predicted else "tn")
        matrix[key] += 1
    sensitivity = ratio(matrix["tp"], matrix["tp"] + matrix["fn"])
    specificity = ratio(matrix["tn"], matrix["tn"] + matrix["fp"])
    observation_count = duplicate_count = 0
    for row in valid:
        texts = [normalize(o["text"]) for o in row["result"]["content"]["observations"]]
        observation_count += len(texts)
        duplicate_count += len(texts) - len(set(texts))
    latencies = [r["elapsed_seconds"] for r in rows if r["attempted"]]
    return {
        "scheduled": len(rows),
        "attempted": sum(r["attempted"] for r in rows),
        "valid": len(valid),
        "schema_validity_scheduled": ratio(len(valid), len(rows)),
        "schema_validity_attempted": ratio(len(valid), sum(r["attempted"] for r in rows)),
        "operational_coverage": ratio(len(valid), len(rows)),
        "appearance_confusion_decided_only": matrix,
        "balanced_accuracy_decided_only": (sensitivity + specificity) / 2
        if sensitivity is not None and specificity is not None
        else None,
        "decision_coverage": ratio(len(decided), len(rows)),
        "indeterminate_count": len(valid) - len(decided),
        "indeterminate_rate_valid": ratio(len(valid) - len(decided), len(valid)),
        "abstained_count": sum(r["result"]["content"]["status"] == "abstained" for r in valid),
        "abstention_rate_valid": ratio(
            sum(r["result"]["content"]["status"] == "abstained" for r in valid), len(valid)
        ),
        "observations": observation_count,
        "duplicate_excess_observations": duplicate_count,
        "exact_normalized_duplicate_rate": ratio(duplicate_count, observation_count),
        "warm_attempt_p50_seconds": percentile(latencies, 0.5),
        "warm_attempt_p95_seconds": percentile(latencies, 0.95),
        "tokens": {
            key: sum(r["tokens"].get(key, 0) for r in rows)
            for key in ("input_tokens", "output_tokens", "visual_tokens")
        },
        "categories": dict(Counter(r["category"] for r in rows)),
        "lexical_label_agreement": label_agreement_metrics(rows),
    }


class EvaluationWorker(Protocol):
    configuration: VisualConfiguration | None
    stats: GenerationStats
    pilot_text: str | None
    memory: MemorySample | None
    load_seconds: float
    available_before_load: int
    cleaned: bool

    def start(self) -> None: ...
    def close(self) -> None: ...
    def describe(self, image: Any, task: Any) -> str: ...


def run_evaluation(
    frozen: FrozenEvaluation,
    catalog: VisionAssetCatalog,
    worker: EvaluationWorker,
    output: Path,
    reference_payload: dict[str, Any] | None = None,
    automatic_only: bool = False,
) -> dict[str, Any]:
    """No retries/restarts: a dead worker leaves explicit scheduled/not-attempted rows."""
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "freeze.private.json", frozen.model_dump(mode="json"))
    if reference_payload is not None:
        write_json(output / "references.frozen.private.json", reference_payload)
    rows: list[dict[str, Any]] = []
    failure = "worker_unavailable"
    ready = False
    cold_started = time.monotonic()
    cold_elapsed = 0.0
    try:
        try:
            worker.start()
            if worker.configuration != frozen.configuration:
                raise ValueError("configuration mismatch")
            ready = True
        except Exception as error:
            failure = (
                error.code
                if isinstance(error, VisualOperationError)
                else "startup_or_config_failure"
            )
            worker.close()
        cold_elapsed = time.monotonic() - cold_started
        service = VisualLanguageService(catalog, worker, frozen.configuration)
        with (output / "records.private.jsonl").open("x", encoding="utf-8") as stream:
            for asset in frozen.assets:
                attempted = ready
                started = time.monotonic()
                if attempted:
                    # A decode/catalog failure never enters the adapter; do not attach
                    # the preceding image's telemetry or raw text to that failure.
                    worker.stats = GenerationStats()
                    worker.pilot_text = None
                    try:
                        result = service.describe(VisualRequest(asset_id=asset.asset_id))
                    except (Exception, KeyboardInterrupt):
                        worker.close()
                        result = VisualFailure(
                            code="inference_failed", message="Evaluation interrupted or failed."
                        )
                    if isinstance(result, VisualSuccess) and (
                        result.provenance.asset_hash != asset.sha256
                        or result.provenance.configuration_hash != frozen.service_configuration_hash
                        or result.provenance.schema_hash != frozen.schema_hash
                    ):
                        result = VisualFailure(
                            code="incompatible_model", message="Provenance mismatch."
                        )
                        worker.close()
                    if isinstance(result, VisualFailure) and worker.cleaned:
                        ready = False
                        failure = result.code
                else:
                    result = VisualFailure(
                        code="unavailable", message="Worker unavailable; not attempted."
                    )
                row = {
                    "asset_id": asset.asset_id,
                    "asset_hash": asset.sha256,
                    "category": asset.category,
                    "anomalous": asset.anomalous,
                    "defect_type": asset.defect_type,
                    "attempted": attempted,
                    "not_attempted_reason": None if attempted else failure,
                    "elapsed_seconds": time.monotonic() - started if attempted else None,
                    "result": result.model_dump(mode="json"),
                    "tokens": worker.stats.model_dump() if attempted else {},
                    "raw_generated_text": worker.pilot_text[:8000]
                    if attempted and worker.pilot_text is not None
                    else None,
                    "memory": worker.memory.model_dump() if worker.memory else None,
                }
                rows.append(row)
                stream.write(json.dumps(row, allow_nan=False) + "\n")
                stream.flush()
    finally:
        worker.close()
    summary = {
        "freeze_id": fingerprint(frozen.model_dump(mode="json")),
        "configuration_id": fingerprint(frozen.configuration.model_dump(mode="json")),
        "metrics": automatic_metrics(rows),
        "cold_load_seconds": worker.load_seconds if worker.load_seconds > 0 else None,
        "cold_start_end_to_end_seconds": cold_elapsed,
        "available_before_load": worker.available_before_load,
        "worker_memory": worker.memory.model_dump() if worker.memory else None,
        "cleanup_complete": worker.cleaned,
        "evaluation_mode": "automatic_only" if automatic_only else "human_references",
        "human_semantic_metrics": "not_evaluated" if automatic_only else "pending human scoring",
    }
    write_json(output / "summary.json", summary)
    return summary
