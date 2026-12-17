from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from deepinvestigator.datasets.manifest import AssetManifestEntry
from deepinvestigator.evaluation.visual_human_scoring import (
    ClaimReview,
    OutputReview,
    human_metrics,
)
from deepinvestigator.evaluation.visual_observations import (
    FrozenAsset,
    FrozenEvaluation,
    HumanReference,
    automatic_metrics,
    normalize,
    references,
    run_evaluation,
    select_sample,
)
from deepinvestigator.vision.detector import fingerprint
from deepinvestigator.vision.language import (
    TASK,
    AtomicObservation,
    VisualConfiguration,
    VisualDescription,
    VisualLanguageService,
    VisualOperationError,
    VisualRequest,
    VisualSuccess,
)
from deepinvestigator.vision.local_vlm import GenerationStats
from deepinvestigator.vision.service import VisionAssetCatalog
from deepinvestigator.vision.vlm_worker import VisualWorker, WorkerSettings


def config() -> VisualConfiguration:
    return VisualConfiguration(
        model_id="fake",
        revision="v1",
        weight_hashes=("a" * 64,),
        processor_hash="b" * 64,
        prompt_hash="c" * 64,
        generation_hash="d" * 64,
        runtime_hash="e" * 64,
    )


def entries(tmp_path: Path) -> list[AssetManifestEntry]:
    result = []
    for category in ("bottle", "cable", "metal_nut"):
        for label in ("good", "type_a", "type_b", "type_c"):
            for index in range(6):
                path = Path(category) / "test" / label / f"{index:03}.png"
                target = tmp_path / path
                target.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (3, 2), (len(result), 0, 0)).save(target)
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
                result.append(
                    AssetManifestEntry(
                        f"asset_{len(result):04}",
                        "mvtec-ad",
                        path.as_posix(),
                        digest,
                        "image/png",
                        "fixture",
                        "test",
                        category,
                        label,
                    )
                )
    return result


class Worker:
    def __init__(self, fail_at: int = -1, fail_load: bool = False) -> None:
        self.configuration: VisualConfiguration | None = config()
        self.stats = GenerationStats()
        self.pilot_text: str | None = None
        self.memory = None
        self.load_seconds = 0.01
        self.available_before_load = 100
        self.cleaned = True
        self.calls = self.starts = self.closes = 0
        self.fail_at, self.fail_load = fail_at, fail_load
        self.recoverable = False

    def start(self) -> None:
        self.starts += 1
        self.cleaned = False
        if self.fail_load:
            raise VisualOperationError("resource_limit")

    def close(self) -> None:
        self.closes += 1
        self.cleaned = True

    def describe(self, image: Image.Image, task: Any) -> str:
        assert image.mode == "RGB" and image.info == {} and not getattr(image, "filename", None)
        assert task == TASK
        self.calls += 1
        self.stats = GenerationStats(input_tokens=64, output_tokens=30, visual_tokens=64)
        if self.calls == self.fail_at:
            self.cleaned = not self.recoverable
            raise VisualOperationError("invalid_output" if self.recoverable else "timeout")
        text = VisualDescription(
            status="observed",
            description="An object.",
            observations=(AtomicObservation(text="A visible object.", uncertainty="clear"),) * 2,
            appearance="no_visible_irregularity",
            limitations=(),
        )
        self.pilot_text = text.model_dump_json()
        return self.pilot_text


class RecoveringResidentFactory:
    def __call__(self) -> Worker:
        resident = Worker(fail_at=2)
        resident.recoverable = True
        return resident


def fixture(tmp_path: Path) -> tuple[FrozenEvaluation, VisionAssetCatalog]:
    selected = select_sample(entries(tmp_path))
    catalog = VisionAssetCatalog(tmp_path, selected)
    result = VisualLanguageService(catalog, Worker(), config()).describe(
        VisualRequest(asset_id=selected[0].asset_id)
    )
    assert isinstance(result, VisualSuccess)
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
        configuration=config(),
        service_configuration_hash=result.provenance.configuration_hash,
        schema_hash=result.provenance.schema_hash,
        settings={},
        worker_limits=WorkerSettings(),
        pilot_hash="f" * 64,
        source_hashes={},
    )
    return frozen, catalog


def test_deterministic_sample_balance_and_diversity(tmp_path: Path) -> None:
    source = entries(tmp_path)
    selected = select_sample(source)
    assert selected == select_sample(list(reversed(source)))
    assert len({e.sha256 for e in selected}) == 30
    for category in ("bottle", "cable", "metal_nut"):
        rows = [e for e in selected if e.category == category]
        assert sum(e.defect_label == "good" for e in rows) == 5
        assert len({e.defect_label for e in rows if e.defect_label != "good"}) == 3


def test_insufficient_sample_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        select_sample(entries(tmp_path)[:5])


def test_real_service_fake_worker_isolation_provenance_cleanup(tmp_path: Path) -> None:
    frozen, catalog = fixture(tmp_path / "dataset")
    worker = Worker()
    summary = run_evaluation(frozen, catalog, worker, tmp_path / "run")
    assert worker.starts == 1 and worker.calls == 30 and worker.cleaned
    assert summary["cleanup_complete"] and summary["metrics"]["valid"] == 30
    assert summary["metrics"]["exact_normalized_duplicate_rate"] == 0.5
    records = [
        json.loads(line)
        for line in (tmp_path / "run/records.private.jsonl").read_text().splitlines()
    ]
    assert len(records) == 30
    assert records[0]["result"]["provenance"]["configuration"] == config().model_dump(mode="json")
    assert len(records[0]["result"]["content"]["observations"]) == 2  # no deduplication
    # Labels may be recorded evaluator-side, never in the service/model-facing result.
    assert all("type_a" not in json.dumps(row["result"]) for row in records)
    with pytest.raises(FileExistsError):
        run_evaluation(frozen, catalog, worker, tmp_path / "run")


@pytest.mark.parametrize("fail_load", [False, True])
def test_failure_records_every_scheduled_asset(tmp_path: Path, fail_load: bool) -> None:
    frozen, catalog = fixture(tmp_path / "dataset")
    worker = Worker(fail_at=2, fail_load=fail_load)
    result = run_evaluation(frozen, catalog, worker, tmp_path / "run")
    assert result["metrics"]["scheduled"] == 30
    assert result["metrics"]["attempted"] == (0 if fail_load else 2)
    assert worker.cleaned and worker.starts == 1
    assert result["metrics"]["valid"] == (0 if fail_load else 1)


def test_configuration_mismatch_fails_before_inference(tmp_path: Path) -> None:
    frozen, catalog = fixture(tmp_path / "dataset")
    worker = Worker()
    worker.configuration = config().model_copy(update={"revision": "wrong"})
    result = run_evaluation(frozen, catalog, worker, tmp_path / "run")
    assert worker.calls == 0 and result["metrics"]["scheduled"] == 30 and worker.cleaned


def test_recoverable_output_does_not_skip_schedule(tmp_path: Path) -> None:
    frozen, catalog = fixture(tmp_path / "dataset")
    worker = Worker(fail_at=2)
    worker.recoverable = True
    result = run_evaluation(frozen, catalog, worker, tmp_path / "run", automatic_only=True)
    assert worker.starts == 1 and worker.calls == 30 and worker.cleaned
    assert result["metrics"]["attempted"] == 30 and result["metrics"]["valid"] == 29
    assert result["metrics"]["operational_coverage"] == 29 / 30
    rows = [
        json.loads(line)
        for line in (tmp_path / "run/records.private.jsonl").read_text().splitlines()
    ]
    assert rows[1]["result"]["code"] == "invalid_output" and "content" not in rows[1]["result"]
    assert "content" in rows[2]["result"]


def test_spawned_worker_attempts_all_30_after_rejection(tmp_path: Path) -> None:
    frozen, catalog = fixture(tmp_path / "dataset")
    worker = VisualWorker(
        RecoveringResidentFactory(), WorkerSettings(min_available_bytes=0, reserve_bytes=0)
    )
    summary = run_evaluation(frozen, catalog, worker, tmp_path / "run", automatic_only=True)
    assert summary["metrics"]["attempted"] == 30
    assert summary["metrics"]["valid"] == 29
    assert worker._request_id == 30 and worker.cleaned and worker.process is None


def test_decode_failure_does_not_reuse_previous_telemetry(tmp_path: Path) -> None:
    frozen, catalog = fixture(tmp_path / "dataset")
    catalog.image_path(frozen.assets[1].asset_id).write_bytes(b"corrupt fixture")
    worker = Worker()
    result = run_evaluation(frozen, catalog, worker, tmp_path / "run")
    assert worker.calls == 29 and result["metrics"]["tokens"]["input_tokens"] == 29 * 64
    rows = [
        json.loads(line)
        for line in (tmp_path / "run/records.private.jsonl").read_text().splitlines()
    ]
    assert rows[1]["result"]["code"] == "decode_failed"
    assert rows[1]["tokens"]["input_tokens"] == 0 and rows[1]["raw_generated_text"] is None


def test_metrics_null_and_normalized_duplicates() -> None:
    empty = automatic_metrics([])
    assert empty["balanced_accuracy_decided_only"] is None
    assert empty["warm_attempt_p95_seconds"] is None
    assert empty["operational_coverage"] is None
    assert empty["exact_normalized_duplicate_rate"] is None
    assert normalize("  Ａ   Visible OBJECT. ") == normalize("a visible object.")
    assert normalize("object.") != normalize("object")  # punctuation is not stripped


def test_appearance_confusion_abstention_denominators() -> None:
    rows = []
    for truth, appearance in (
        (True, "visible_irregularity"),
        (False, "visible_irregularity"),
        (True, "no_visible_irregularity"),
        (False, "no_visible_irregularity"),
        (True, "indeterminate"),
    ):
        rows.append(
            {
                "anomalous": truth,
                "category": "bottle",
                "attempted": True,
                "elapsed_seconds": 1.0,
                "tokens": {},
                "result": {
                    "content": {
                        "appearance": appearance,
                        "status": "abstained" if appearance == "indeterminate" else "observed",
                        "observations": [],
                    }
                },
            }
        )
    result = automatic_metrics(rows)
    assert result["appearance_confusion_decided_only"] == {"tp": 1, "fp": 1, "tn": 1, "fn": 1}
    assert result["balanced_accuracy_decided_only"] == 0.5
    assert result["decision_coverage"] == 0.8
    assert result["abstention_rate_valid"] == result["indeterminate_rate_valid"] == 0.2
    assert automatic_metrics(rows[:1])["balanced_accuracy_decided_only"] is None


def test_reference_gate_requires_real_review(tmp_path: Path) -> None:
    frozen, _ = fixture(tmp_path / "dataset")
    refs = tmp_path / "references.json"
    data = {
        "freeze_id": fingerprint(frozen.model_dump(mode="json")),
        "references": [
            HumanReference(asset_id=a.asset_id).model_dump(mode="json") for a in frozen.assets
        ],
    }
    refs.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="human"):
        references(refs, frozen)
    for row in data["references"]:
        row.update(reviewed=True, reviewer="test reviewer", object_attributes=["test attribute"])
    refs.write_text(json.dumps(data))
    assert len(references(refs, frozen)) == 30


def test_human_scoring_denominators_and_pending_guard() -> None:
    ref = HumanReference(
        asset_id="asset_1", reviewed=True, reviewer="human", useful_observations=("object visible",)
    )
    records = [
        {
            "asset_id": "asset_1",
            "result": {
                "content": {"description": "Object", "observations": [], "status": "observed"}
            },
        }
    ]
    with pytest.raises(ValueError):
        human_metrics(records, [ref], [OutputReview(asset_id="asset_1")])
    review = OutputReview(
        asset_id="asset_1",
        reviewed=True,
        reviewer="human",
        claims=(ClaimReview(source="description", claim="Object", verdict="supported"),),
        useful_covered_indices=(0,),
    )
    result = human_metrics(records, [ref], [review])
    assert result["supported_claim_rate"] == result["useful_coverage"] == 1.0
    assert result["abstention_appropriateness"] is None
