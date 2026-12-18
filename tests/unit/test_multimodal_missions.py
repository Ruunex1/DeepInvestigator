"""Native composition integration; real existing factory data, deterministic detector/provider."""

import hashlib
import json
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from deepinvestigator.api.app import create_app
from deepinvestigator.datasets.analytics import FactoryAnalytics
from deepinvestigator.domain.models import MissionBudget
from deepinvestigator.llm.models import CompletionResponse, ToolCall
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.services.config import MissionSettings
from deepinvestigator.services.missions import FileCheckpointStore
from deepinvestigator.vision.detector import DetectionResult
from deepinvestigator.vision.patchcore import PatchCoreConfig, PatchCoreDetector


@pytest.fixture
def vision(tmp_path, monkeypatch):
    root = tmp_path / "assets"
    image = root / "bottle/test/good/1.png"
    image.parent.mkdir(parents=True)
    Image.new("RGB", (2, 2)).save(image)
    manifest = tmp_path / "assets.json"
    manifest.write_text(
        json.dumps(
            {
                "source_id": "mvtec-ad",
                "assets": [
                    {
                        "asset_id": "asset_001",
                        "source_id": "mvtec-ad",
                        "relative_path": "bottle/test/good/1.png",
                        "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                        "media_type": "image/png",
                        "provenance": "MVTec AD",
                        "source_split": "test",
                        "category": "bottle",
                        "defect_label": "good",
                    }
                ],
            }
        )
    )
    config = tmp_path / "config.json"
    config.write_text(PatchCoreConfig(category="bottle", weight_sha256="a" * 64).model_dump_json())
    weights, bank = tmp_path / "weights", tmp_path / "bank"
    weights.write_bytes(b"fixture")
    bank.write_bytes(b"fixture")
    counts = {"load": 0, "predict": 0}

    def load(cls, configuration, path):
        counts["load"] += 1
        return cls(configuration, lambda batch: (None, None))

    def load_bank(self, path, *, fit_split_fingerprint):
        self._threshold = 1.0
        self._calibration_id = "fixture-calibration"

    def predict(self, image):
        counts["predict"] += 1
        return DetectionResult(
            metadata=self.metadata,
            anomaly_score=2.0,
            image_width=image.width,
            image_height=image.height,
            limitations=["Deterministic fixture; no inference"],
        )

    monkeypatch.setattr(PatchCoreDetector, "from_local_weights", classmethod(load))
    monkeypatch.setattr(PatchCoreDetector, "load_bank", load_bank)
    monkeypatch.setattr(PatchCoreDetector, "predict", predict)
    return (
        dict(
            vision_enabled=True,
            vision_config=config,
            vision_weights=weights,
            vision_bank=bank,
            vision_fit_sha256="b" * 64,
            vision_category="bottle",
            vision_root=root,
            vision_manifest=manifest,
        ),
        counts,
        image,
    )


class Provider:
    def __init__(self, names):
        self.names = list(names)
        self.requests = []
        self.ids = []

    def complete(self, request):
        self.requests.append(request.model_copy(deep=True))
        if request.messages[-1].role == "tool":
            self.ids.extend(
                json.loads(request.messages[-1].content)["output"].get("evidence_ids", [])
            )
        if not self.names:
            return CompletionResponse(
                content=json.dumps(
                    {
                        "findings": [
                            {
                                "statement": "Unsupported multimodal claim",
                                "kind": "inference",
                                "evidence_ids": self.ids,
                            }
                        ]
                    }
                )
            )
        name = self.names.pop(0)
        args = {
            "search_documents": {"query": "manual"},
            "query_dataset": {"table": "machines"},
            "calculate_statistics": {"metric": "count", "filters": {"machine_id": "M-A-01"}},
            "inspect_image": {"asset_id": "asset_001"},
        }[name]
        if name == "calculate_statistics":
            previous = json.loads(request.messages[-1].content)
            args["filters"]["machine_id"] = previous["output"]["observations"][0]["records"][0][
                "machine_id"
            ]
        return CompletionResponse(
            tool_calls=[ToolCall(id=f"c{len(self.requests)}", name=name, arguments=args)]
        )


@pytest.mark.parametrize("analytics,visual", [(True, False), (False, True), (True, True)])
def test_application_native_missions(
    analytics, visual, vision, tmp_path, monkeypatch, factory_dataset
):
    import deepinvestigator.api.app as module

    names = ["search_documents"] + (["query_dataset", "calculate_statistics"] if analytics else [])
    names += ["inspect_image"] if visual else []
    provider = Provider(names)
    monkeypatch.setattr(module, "create_llm_provider", lambda settings: provider)
    settings = MissionSettings(
        iterative=True,
        max_steps=30,
        max_rounds=6,
        analytics_directory=factory_dataset if analytics else None,
        **(vision[0] if visual else {}),
    )
    retrieval = RetrievalService(extractor=lambda content: ["manual reference"])
    retrieval.ingest_pdf("manual.pdf", b"fixture")
    app = create_app(retrieval_service=retrieval, mission_settings=settings)
    service = app.state.mission_service
    service._store = FileCheckpointStore(tmp_path / "checkpoints")
    with TestClient(app) as client:
        response = client.post("/v1/missions", json={"objective": "inspect"})
        mission_id = response.json()["mission_id"]
        mission = client.get(f"/v1/missions/{mission_id}").json()
    assert mission["status"] == "completed"
    assert not mission["findings"]
    assert mission["budget"]["tool_calls_used"] == len(names)
    assert all(result["status"] == "success" for result in mission["tool_results"])
    assert len(mission["evidence"]) == len(names)
    assert vision[1]["predict"] == int(visual)
    assert vision[1]["load"] == int(visual)
    restored = service._store.load(service.get(UUID(mission_id)).id)
    assert len(restored.evidence) == len(names)
    assert provider.ids


def test_default_and_invalid_configuration(tmp_path, factory_dataset):
    default = create_app(mission_settings=MissionSettings()).state.mission_service
    assert [t.name for t in default._tools.definitions] == ["echo_objective", "search_documents"]
    assert default.create("inspect").execution is None
    with pytest.raises(ValueError):
        MissionSettings(analytics_directory=factory_dataset)
    with pytest.raises(ValueError):
        MissionSettings(iterative=True, vision_enabled=True)
    with pytest.raises((OSError, ValueError)):
        create_app(mission_settings=MissionSettings(iterative=True, analytics_directory=tmp_path))


@pytest.mark.parametrize("asset_id", ["asset_unknown", "../image.png", "https://example.com/image"])
def test_unknown_and_invalid_assets(vision, asset_id):
    from deepinvestigator.services.config import multimodal_tools

    registry, _ = multimodal_tools(MissionSettings(iterative=True, **vision[0]), RetrievalService())
    evidence = []
    result = registry.execute_mission(
        ToolCall(id="1", name="inspect_image", arguments={"asset_id": asset_id}), evidence
    )
    assert result.status == "failure"
    assert not evidence
    assert vision[1]["predict"] == 0


def test_changed_content_and_category_rejected(vision):
    from deepinvestigator.services.config import multimodal_tools

    registry, _ = multimodal_tools(MissionSettings(iterative=True, **vision[0]), RetrievalService())
    vision[2].write_bytes(b"changed")
    result = registry.execute_mission(
        ToolCall(id="1", name="inspect_image", arguments={"asset_id": "asset_001"}), []
    )
    assert result.status == "failure"
    assert vision[1]["predict"] == 0


def test_real_backend_exactly_once_and_atomic_conflict(monkeypatch, factory_dataset):
    from deepinvestigator.tools.registry import ToolRegistry
    from deepinvestigator.tools.structured_analytics import CalculateStatisticsTool

    backend = FactoryAnalytics(factory_dataset)
    calls = []
    original = backend.analyze

    def analyze(request):
        calls.append(request)
        return original(request)

    monkeypatch.setattr(backend, "analyze", analyze)
    registry = ToolRegistry([CalculateStatisticsTool(backend)])
    evidence = []
    call = ToolCall(id="1", name="calculate_statistics", arguments={"metric": "defect_rate"})
    assert registry.execute_mission(call, evidence).status == "success"
    assert len(calls) == 1
    evidence[0].content = "immutable conflict"
    before = evidence.copy()
    assert registry.execute_mission(call, evidence).status == "failure"
    assert len(calls) == 2
    assert evidence == before
    backend.close()


def test_missing_bank_is_explicit_blocker(vision):
    settings = MissionSettings(iterative=True, **{**vision[0], "vision_bank": Path("missing-bank")})
    with pytest.raises(ValueError, match="artifact is missing"):
        create_app(mission_settings=settings)
    assert vision[1]["load"] == 0


def test_catalog_category_mismatch_rejected(vision):
    from dataclasses import replace

    from deepinvestigator.services.config import multimodal_tools

    registry, _ = multimodal_tools(MissionSettings(iterative=True, **vision[0]), RetrievalService())
    tool = registry._tools["inspect_image"]
    tool._catalog._entries["asset_001"] = replace(
        tool._catalog._entries["asset_001"], category="cable"
    )
    result = registry.execute_mission(
        ToolCall(id="1", name="inspect_image", arguments={"asset_id": "asset_001"}), []
    )
    assert result.status == "failure"
    assert vision[1]["predict"] == 0


def test_native_checkpoint_recovery_without_reexecution(tmp_path, monkeypatch, factory_dataset):
    from deepinvestigator.domain.models import MissionStatus
    from deepinvestigator.services.config import multimodal_tools
    from deepinvestigator.services.missions import MissionService

    registry, backend = multimodal_tools(
        MissionSettings(iterative=True, analytics_directory=factory_dataset), RetrievalService()
    )
    calls = []
    original = backend.records

    def records(request):
        calls.append(request)
        return original(request)

    monkeypatch.setattr(backend, "records", records)
    instance = MissionService(
        provider=Provider(["query_dataset"]),
        tools=registry,
        iterative=True,
        max_rounds=1,
        default_budget=MissionBudget(max_steps=30),
        checkpoint_store=FileCheckpointStore(tmp_path),
    )
    mission = instance.submit("inspect")
    assert mission.status == "budget_exhausted"
    mission.status = MissionStatus.INTERRUPTED
    mission.execution.max_rounds = 2
    instance._save(mission)
    restored = MissionService(
        provider=Provider([]), tools=registry, checkpoint_store=FileCheckpointStore(tmp_path)
    ).resume(mission.id)
    assert restored.status == "completed"
    assert len(calls) == 1
    assert len(restored.evidence) == 1
    assert restored.budget.tool_calls_used == 1
    backend.close()


def test_visual_typed_claim_actual_mission(vision, tmp_path, monkeypatch):
    import deepinvestigator.api.app as module

    class VisualProvider:
        def complete(self, request):
            if request.messages[-1].role != "tool":
                return CompletionResponse(
                    tool_calls=[
                        ToolCall(
                            id="image", name="inspect_image", arguments={"asset_id": "asset_001"}
                        )
                    ]
                )
            observation = json.loads(request.messages[-1].content)["output"]["observations"][0]
            evidence_id = observation.pop("evidence_id")
            return CompletionResponse(
                content=json.dumps(
                    {
                        "findings": [
                            {
                                "statement": "Unsupported diagnosis",
                                "kind": "diagnosis",
                                "evidence_ids": [evidence_id],
                                "claim": {"type": "visual_anomaly", "observation": observation},
                            }
                        ]
                    }
                )
            )

    monkeypatch.setattr(module, "create_llm_provider", lambda settings: VisualProvider())
    app = create_app(mission_settings=MissionSettings(iterative=True, **vision[0]))
    service = app.state.mission_service
    service._store = FileCheckpointStore(tmp_path / "checkpoints")
    mission = service.submit("inspect")
    assert mission.status == "completed"
    assert len(mission.findings) == 1
    assert "Unsupported diagnosis" not in mission.report.summary
    assert "anomaly distance" in mission.report.summary
    assert vision[1]["predict"] == 1


def test_backend_cleanup_after_composition_failure(factory_dataset, monkeypatch):
    import deepinvestigator.api.app as module

    closed = []
    original = FactoryAnalytics.close

    def close(self):
        closed.append(self)
        original(self)

    def fail(settings):
        raise ValueError("provider configuration failure")

    monkeypatch.setattr(FactoryAnalytics, "close", close)
    monkeypatch.setattr(module, "create_llm_provider", fail)
    with pytest.raises(ValueError, match="provider configuration"):
        create_app(
            mission_settings=MissionSettings(iterative=True, analytics_directory=factory_dataset)
        )
    assert len(closed) == 1
