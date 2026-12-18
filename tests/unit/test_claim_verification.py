"""Deterministic modality verification through actual native data and mission execution."""

import json

import pytest
from pydantic import ValidationError

from deepinvestigator.datasets.analytics import FactoryAnalytics
from deepinvestigator.domain.claims import AnalyticsClaim, VisualClaim
from deepinvestigator.domain.models import Evidence, Finding, MissionBudget, MissionStatus
from deepinvestigator.domain.provenance import VisualProvenance
from deepinvestigator.llm.models import CompletionResponse, ToolCall
from deepinvestigator.services.claim_verification import verify_typed_claim
from deepinvestigator.services.evidence import collect_analytics_evidence
from deepinvestigator.services.missions import FileCheckpointStore, MissionService
from deepinvestigator.tools.registry import ToolRegistry
from deepinvestigator.tools.structured_analytics import CalculateStatisticsTool
from deepinvestigator.vision.detector import DetectorMetadata


@pytest.fixture
def numerical(factory_dataset):
    backend = FactoryAnalytics(factory_dataset)
    tool = CalculateStatisticsTool(backend)
    evidence = collect_analytics_evidence([], tool, {"metric": "defect_rate"})[0]
    yield evidence, tool
    backend.close()


def proposal(evidence):
    claim_type = AnalyticsClaim if evidence.provenance.modality == "analytics" else VisualClaim
    return Finding(
        statement="The machine caused every defect; probability 100%",
        kind="diagnosis",
        confidence=1.0,
        evidence_ids=[evidence.id],
        claim=claim_type(observation=evidence.provenance),
    )


def test_analytics_verified_prose_is_rebuilt(numerical):
    evidence, _ = numerical
    checked = verify_typed_claim(proposal(evidence), [evidence])
    assert checked.status == "supported"
    assert "caused" not in checked.finding.statement
    assert "sampled inspections, not population defects" in checked.finding.statement
    assert checked.finding.confidence is None
    assert checked.finding.kind == "observation"
    assert checked.limitations


@pytest.mark.parametrize(
    "field,value",
    [
        ("value", 999.0),
        ("group", "fabricated"),
        ("valid_count", 999),
        ("missing_count", 9),
    ],
)
def test_incorrect_result(numerical, field, value):
    evidence, _ = numerical
    finding = proposal(evidence).model_copy(deep=True)
    setattr(finding.claim.observation.result, field, value)
    assert verify_typed_claim(finding, [evidence]).status in {"contradiction", "invalid_input"}


@pytest.mark.parametrize(
    "field,value",
    [
        ("unit", "population defects"),
        ("numerator", 0),
        ("denominator", 999),
        ("dataset_version", "other"),
        ("manifest_sha256", "a" * 64),
        ("calculation", "other"),
        ("source_table", "batches"),
        ("record_ids_sha256", "a" * 64),
        ("limitations", ["population rate"]),
    ],
)
def test_incorrect_provenance(numerical, field, value):
    evidence, _ = numerical
    finding = proposal(evidence).model_copy(deep=True)
    for source in (
        finding.claim.observation.provenance,
        finding.claim.observation.result.provenance,
    ):
        setattr(source, field, value)
    assert verify_typed_claim(finding, [evidence]).status in {"contradiction", "invalid_input"}


def test_filters_metrics_groups_and_scope(numerical):
    evidence, _ = numerical
    for change in ("filters", "metric", "group_by"):
        finding = proposal(evidence).model_copy(deep=True)
        query = finding.claim.observation.query
        if change == "filters":
            query.filters.machine_id = "other"
        elif change == "metric":
            query.metric = "mean"
        else:
            query.group_by = "machine_id"
        assert verify_typed_claim(finding, [evidence]).status in {"contradiction", "invalid_input"}
    raw = proposal(evidence).claim.model_dump(mode="json")
    with pytest.raises(ValidationError):
        AnalyticsClaim.model_validate({**raw, "scope": "population"})


@pytest.mark.parametrize(
    "metric",
    [
        "count",
        "missing_count",
        "valid_count",
        "mean",
        "median",
        "min",
        "max",
        "pstdev",
        "violation_rate",
    ],
)
def test_native_statistic_types(numerical, metric):
    _, tool = numerical
    arguments = {"metric": metric, "filters": {"machine_id": "M-A-01"}}
    if metric == "violation_rate":
        arguments.update(threshold=80.0, unit="degC")
    evidence = collect_analytics_evidence([], tool, arguments)[0]
    assert verify_typed_claim(proposal(evidence), [evidence]).status == "supported"


def test_empty_and_record_pages_abstain(numerical):
    _, tool = numerical
    evidence = collect_analytics_evidence(
        [], tool, {"metric": "mean", "filters": {"machine_id": "absent"}}
    )[0]
    assert verify_typed_claim(proposal(evidence), [evidence]).status == "unsupported"
    from deepinvestigator.tools.structured_analytics import QueryDatasetTool

    page = collect_analytics_evidence([], QueryDatasetTool(tool._analytics), {"table": "machines"})[
        0
    ]
    with pytest.raises(ValidationError):
        AnalyticsClaim(observation=page.provenance)


@pytest.fixture
def visual_evidence():
    return Evidence(
        id="visual-fixture",
        source="asset_1",
        content="native observation",
        provenance=VisualProvenance(
            asset_id="asset_1",
            content_sha256="a" * 64,
            detector=DetectorMetadata(
                detector_id="resnet18-patchcore-v1",
                configuration_fingerprint="b" * 64,
                threshold=1.0,
                calibration_id="cal1",
            ),
            anomaly_score=2.0,
            decision="anomalous",
            image_width=2,
            image_height=2,
            limitations=["distance only"],
        ),
    )


def test_visual_claim_and_banned_interpretations(visual_evidence):
    checked = verify_typed_claim(proposal(visual_evidence), [visual_evidence])
    assert checked.status == "supported"
    assert "probability 100%" not in checked.finding.statement
    assert "not a probability" in checked.finding.statement
    raw = proposal(visual_evidence).claim.model_dump(mode="json")
    for claim_type in ("diagnosis", "probability", "localization", "causal", "relationship"):
        with pytest.raises(ValidationError):
            VisualClaim.model_validate({**raw, "type": claim_type})


@pytest.mark.parametrize(
    "field,value",
    [
        ("asset_id", "asset_other"),
        ("anomaly_score", 9.0),
        ("decision", "normal"),
        ("score_semantics", "probability"),
        ("localization_artifacts", ["invented-mask"]),
    ],
)
def test_visual_mismatches(visual_evidence, field, value):
    finding = proposal(visual_evidence).model_copy(deep=True)
    setattr(finding.claim.observation, field, value)
    assert verify_typed_claim(finding, [visual_evidence]).status in {
        "contradiction",
        "invalid_input",
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("threshold", 9.0),
        ("calibration_id", None),
        ("detector_id", "other"),
        ("configuration_fingerprint", "c" * 64),
    ],
)
def test_detector_mismatch(visual_evidence, field, value):
    finding = proposal(visual_evidence).model_copy(deep=True)
    metadata = finding.claim.observation.detector.model_copy(update={field: value})
    finding.claim.observation.detector = metadata
    assert verify_typed_claim(finding, [visual_evidence]).status in {
        "contradiction",
        "invalid_input",
    }


def test_invalid_mixed_citations(numerical, visual_evidence):
    evidence, _ = numerical
    finding = proposal(evidence)
    finding.evidence_ids.append(visual_evidence.id)
    assert verify_typed_claim(finding, [evidence, visual_evidence]).status == "unsupported"
    finding.evidence_ids = ["fabricated"]
    assert verify_typed_claim(finding, [evidence]).status == "invalid_input"
    finding.evidence_ids = [visual_evidence.id]
    assert verify_typed_claim(finding, [visual_evidence]).status == "unsupported"


def test_iterative_grounded_reporting_and_checkpoint_reverification(numerical, tmp_path):
    _, tool = numerical

    class Provider:
        def complete(self, request):
            if request.messages[-1].role != "tool":
                return CompletionResponse(
                    tool_calls=[
                        ToolCall(
                            id="stats",
                            name="calculate_statistics",
                            arguments={"metric": "defect_rate"},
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
                                "statement": "Fabricated causal diagnosis",
                                "kind": "diagnosis",
                                "evidence_ids": [evidence_id],
                                "claim": {"type": "analytics", "observation": observation},
                            }
                        ]
                    }
                )
            )

    service = MissionService(
        provider=Provider(),
        tools=ToolRegistry([tool]),
        iterative=True,
        checkpoint_store=FileCheckpointStore(tmp_path),
        default_budget=MissionBudget(max_steps=30),
    )
    mission = service.submit("inspect")
    assert mission.status == "completed"
    assert len(mission.findings) == 1
    assert "Fabricated" not in mission.report.summary
    assert "sampled inspections" in mission.report.summary
    assert any("missing" in limit for limit in mission.report.limitations)
    mission.status = MissionStatus.INTERRUPTED
    mission.findings[0].claim.observation.result.value = 999
    # Drop final output so only the retained, tampered candidate is checked on resume.
    mission.execution.final = CompletionResponse(content='{"findings": []}')
    service._save(mission)
    restored = MissionService(
        provider=Provider(),
        tools=ToolRegistry([tool]),
        checkpoint_store=FileCheckpointStore(tmp_path),
    ).resume(mission.id)
    assert restored.status == "completed"
    assert not restored.findings
    assert "Insufficient verified evidence" in restored.report.summary
    assert any("contradiction" in item for item in restored.report.limitations)


def test_legacy_finding_serialization():
    finding = Finding(statement="historical", kind="fact", evidence_ids=["doc"])
    assert "claim" not in finding.model_dump()
    assert Finding.model_validate_json(finding.model_dump_json()) == finding


def test_grouped_observations_have_individual_ids(numerical):
    _, tool = numerical
    result = ToolRegistry([tool]).execute_mission(
        ToolCall(
            id="groups",
            name="calculate_statistics",
            arguments={"metric": "count", "group_by": "machine_id"},
        ),
        [],
    )
    observations = result.output["observations"]
    assert len(observations) == 3
    assert {item["evidence_id"] for item in observations} == set(result.output["evidence_ids"])
    assert len({item["result"]["group"] for item in observations}) == 3


def test_bounded_float_tolerance_and_exact_counts(numerical):
    evidence, _ = numerical
    finding = proposal(evidence).model_copy(deep=True)
    finding.claim.observation.result.value += 1e-10
    assert verify_typed_claim(finding, [evidence]).status == "supported"
    finding.claim.observation.result.value += 1e-4
    assert verify_typed_claim(finding, [evidence]).status == "contradiction"
    finding = proposal(evidence).model_copy(deep=True)
    finding.claim.observation.result.valid_count = float(
        finding.claim.observation.result.valid_count
    )
    assert verify_typed_claim(finding, [evidence]).status == "invalid_input"


def test_operational_failure_distinct(numerical, monkeypatch):
    import deepinvestigator.services.claim_verification as module

    evidence, _ = numerical

    def fail(*args):
        raise RuntimeError("private error")

    monkeypatch.setattr(module, "_equal", fail)
    result = verify_typed_claim(proposal(evidence), [evidence])
    assert result.status == "error"
    assert result.finding is None


def test_explicit_document_claim_routes_to_text_verifier(tmp_path):
    from deepinvestigator.domain.claims import DocumentClaim
    from deepinvestigator.llm.providers import MockLLMProvider
    from deepinvestigator.semantic import ScriptedVerifier, VerificationResult

    verifier = ScriptedVerifier(
        [
            VerificationResult(
                status="completed",
                verdict="supported",
                relevant_evidence_ids=("doc",),
                verifier_id="fixture",
            )
        ]
    )
    service = MissionService(
        provider=MockLLMProvider(),
        tools=ToolRegistry([]),
        semantic_verifier=verifier,
        checkpoint_store=FileCheckpointStore(tmp_path),
    )
    finding = Finding(
        statement="document statement",
        kind="fact",
        evidence_ids=["doc"],
        claim=DocumentClaim(statement="document statement"),
    )
    accepted, _ = service._verify_semantics(
        [finding], [Evidence(id="doc", source="manual", content="document statement")]
    )
    assert accepted == [finding]
    finding.statement = "different statement"
    accepted, limitations = service._verify_semantics(
        [finding], [Evidence(id="doc", source="manual", content="document statement")]
    )
    assert not accepted
    assert any("invalid_input" in item for item in limitations)


def test_uncalibrated_score_only_and_impossible_decision(visual_evidence):
    provenance = visual_evidence.provenance
    provenance.detector = provenance.detector.model_copy(
        update={"threshold": None, "calibration_id": None}
    )
    provenance.decision = None
    checked = verify_typed_claim(proposal(visual_evidence), [visual_evidence])
    assert checked.status == "supported"
    assert "decision=None" in checked.finding.statement
    finding = proposal(visual_evidence)
    finding.claim = finding.claim.model_copy(deep=True)
    finding.claim.observation.decision = "anomalous"
    assert verify_typed_claim(finding, [visual_evidence]).status == "invalid_input"


def test_empty_count_and_public_snapshot_use_recorded_values(numerical):
    _, tool = numerical
    evidence = collect_analytics_evidence(
        [], tool, {"metric": "count", "filters": {"machine_id": "absent"}}
    )[0]
    assert verify_typed_claim(proposal(evidence), [evidence]).status == "supported"
    evidence = collect_analytics_evidence([], tool, {"metric": "defect_rate"})[0]
    finding = proposal(evidence).model_copy(deep=True)
    finding.claim.observation.result.value += 1e-10
    checked = verify_typed_claim(finding, [evidence])
    assert checked.finding.claim.observation.result.value == evidence.provenance.result.value
