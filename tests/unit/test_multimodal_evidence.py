"""Deterministic evidence promotion tests; no datasets generated or models run."""

import hashlib
import io
import json

import pytest
from PIL import Image
from pydantic import ValidationError

from deepinvestigator.datasets.analytics import (
    AnalysisResult,
    FactoryAnalytics,
    Filters,
    Provenance,
)
from deepinvestigator.domain.models import Evidence, Finding, Mission
from deepinvestigator.domain.provenance import VisualProvenance
from deepinvestigator.llm.providers import MockLLMProvider
from deepinvestigator.services.evidence import collect_analytics_evidence, collect_visual_evidence
from deepinvestigator.services.missions import FileCheckpointStore, MissionService
from deepinvestigator.tools.registry import ToolRegistry
from deepinvestigator.tools.structured_analytics import CalculateStatisticsTool
from deepinvestigator.vision.detector import DetectionResult
from deepinvestigator.vision.patchcore import PatchCoreConfig, PatchCoreDetector


@pytest.fixture
def stats(monkeypatch):
    provenance = Provenance(
        dataset_version="fixture-v1",
        manifest_sha256="a" * 64,
        source_table="sensor_readings",
        filters=Filters(),
        calculation="count; group_by=None; threshold=None None; direction=above",
        unit="count",
        numerator=None,
        denominator=None,
        record_count=1,
        record_ids=["r1"],
        record_ids_sha256=hashlib.sha256(b'["r1"]').hexdigest(),
        ids_truncated=False,
        missing_handling="null excluded",
        limitations=["Fictional; not causal"],
    )
    result = AnalysisResult(
        group=None, value=1, valid_count=1, missing_count=0, provenance=provenance
    )
    backend = object.__new__(FactoryAnalytics)
    backend.dataset_version = "fixture-v1"
    backend.manifest_sha256 = "a" * 64
    monkeypatch.setattr(FactoryAnalytics, "analyze", lambda self, request: [result])
    return CalculateStatisticsTool(backend), result


@pytest.fixture
def visual(monkeypatch):
    detector = PatchCoreDetector(
        PatchCoreConfig(category="fixture", weight_sha256="a" * 64), lambda batch: (None, None)
    )
    detector._threshold = 1.0
    detector._calibration_id = "calibration-fixture"
    monkeypatch.setattr(
        PatchCoreDetector,
        "predict",
        lambda self, image: DetectionResult(
            metadata=self.metadata,
            anomaly_score=2.0,
            image_width=image.width,
            image_height=image.height,
            limitations=["Fixture distance"],
        ),
    )
    stream = io.BytesIO()
    Image.new("RGB", (2, 2)).save(stream, format="PNG")
    return detector, [("opaque-1", stream.getvalue())]


def test_analytics_stable_deduplicated_and_conflicting(stats):
    tool, result = stats
    evidence = []
    first = collect_analytics_evidence(evidence, tool, {"metric": "count"})[0]
    collect_analytics_evidence(evidence, tool, {"metric": "count"})
    assert len(evidence) == 1
    assert first.id.startswith("analytics-")
    assert first.provenance.result.value == 1
    result.value = 9
    with pytest.raises(ValueError, match="Conflicting"):
        collect_analytics_evidence(evidence, tool, {"metric": "count"})
    assert evidence == [first]


@pytest.mark.parametrize(
    "field,value",
    [
        ("manifest_sha256", "bad"),
        ("record_ids_sha256", "b" * 64),
        ("record_count", -1),
        ("numerator", 5),
        ("source_table", "unknown"),
    ],
)
def test_invalid_provenance_atomic(stats, field, value):
    tool, result = stats
    evidence = collect_analytics_evidence([], tool, {"metric": "count"})
    before = evidence.copy()
    setattr(result.provenance, field, value)
    with pytest.raises(ValueError):
        collect_analytics_evidence(evidence, tool, {"metric": "count"})
    assert evidence == before


@pytest.mark.parametrize("value", [float("inf"), float("nan"), float("-inf")])
def test_nonfinite_analytics(stats, value):
    tool, result = stats
    result.value = value
    with pytest.raises(ValueError):
        collect_analytics_evidence([], tool, {"metric": "count"})


def test_native_boundary(stats, visual):
    tool, _ = stats

    class Impostor(CalculateStatisticsTool):
        pass

    with pytest.raises(ValueError, match="Untrusted"):
        collect_analytics_evidence([], Impostor(tool._analytics), {"metric": "count"})
    with pytest.raises(ValueError, match="Untrusted"):
        collect_visual_evidence([], object(), visual[1])


def test_visual_identity_atomicity_and_conflict(visual, monkeypatch):
    detector, assets = visual
    evidence = []
    first = collect_visual_evidence(evidence, detector, assets)[0]
    collect_visual_evidence(evidence, detector, assets)
    assert len(evidence) == 1
    assert first.provenance.decision == "anomalous"
    assert first.provenance.localization_artifacts == []
    with pytest.raises(ValueError):
        collect_visual_evidence(evidence, detector, assets + [("other", b"not an image")])
    assert evidence == [first]
    monkeypatch.setattr(
        PatchCoreDetector,
        "predict",
        lambda self, image: DetectionResult(
            metadata=self.metadata,
            anomaly_score=3,
            image_width=2,
            image_height=2,
            limitations=["Fixture distance"],
        ),
    )
    with pytest.raises(ValueError, match="Conflicting"):
        collect_visual_evidence(evidence, detector, assets)
    assert evidence == [first]


def test_visual_validation(visual):
    detector, assets = visual
    item = collect_visual_evidence([], detector, assets)[0].provenance.model_dump()
    for key, value in [
        ("anomaly_score", float("nan")),
        ("content_sha256", "invalid"),
        ("decision", "normal"),
    ]:
        with pytest.raises(ValidationError):
            VisualProvenance.model_validate({**item, key: value})


def test_mixed_checkpoint_and_fail_closed(stats, visual, tmp_path):
    evidence = [Evidence(id="doc", source="manual", content="A supported document fact")]
    old = evidence[0].model_dump()
    assert "provenance" not in old
    collect_analytics_evidence(evidence, stats[0], {"metric": "count"})
    collect_visual_evidence(evidence, *visual)
    mission = Mission(objective="inspect", evidence=evidence)
    store = FileCheckpointStore(tmp_path)
    store.save(mission)
    restored = store.load(mission.id)
    assert restored.evidence == evidence
    assert restored.evidence[0].model_dump() == old
    assert (
        json.loads(restored.model_dump_json())["evidence"][1]["provenance"]["modality"]
        == "analytics"
    )

    class MustNotVerify:
        def verify(self, request):
            pytest.fail("Non-document finding reached text semantic verifier")

    service = MissionService(
        provider=MockLLMProvider(), tools=ToolRegistry([]), semantic_verifier=MustNotVerify()
    )
    findings = [
        Finding(statement="unsupported", kind="inference", evidence_ids=[e.id])
        for e in evidence[1:]
    ]
    findings.append(
        Finding(statement="mixed", kind="inference", evidence_ids=["doc", evidence[1].id])
    )
    accepted, limitations = service._verify_semantics(findings, evidence)
    assert not accepted
    assert limitations


def test_native_records_collected_with_provenance(stats, monkeypatch):
    from deepinvestigator.datasets.analytics import RecordResult
    from deepinvestigator.tools.structured_analytics import QueryDatasetTool

    stats_tool, result = stats
    provenance = result.provenance.model_copy(
        update={
            "source_table": "production_lines",
            "record_ids": ["L1"],
            "record_ids_sha256": hashlib.sha256(b'["L1"]').hexdigest(),
            "calculation": "ordered primary key; offset=0; limit=100",
        }
    )
    output = RecordResult(
        rows=[{"line_id": "L1", "name": "fixture", "product_type": "test"}],
        total_count=1,
        provenance=provenance,
    )
    monkeypatch.setattr(FactoryAnalytics, "records", lambda self, request: output)
    items = collect_analytics_evidence(
        [], QueryDatasetTool(stats_tool._analytics), {"table": "production_lines"}
    )
    assert items[0].provenance.records[0]["line_id"] == "L1"


def test_malformed_second_group_rejects_complete_batch(stats, monkeypatch):
    tool, first = stats
    second = first.model_copy(deep=True)
    second.group = "second"
    second.value = float("nan")
    monkeypatch.setattr(FactoryAnalytics, "analyze", lambda self, request: [first, second])
    existing = [Evidence(id="original", source="doc", content="retained")]
    before = existing.copy()
    with pytest.raises(ValueError):
        collect_analytics_evidence(existing, tool, {"metric": "count"})
    assert existing == before
