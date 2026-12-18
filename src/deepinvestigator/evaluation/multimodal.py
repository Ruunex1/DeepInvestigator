"""Scripted real-application multimodal development evaluation; no ML inference."""

import csv
import hashlib
import json
import math
import os
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter
from typing import Any, cast
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient
from PIL import Image

from deepinvestigator.api.app import create_app
from deepinvestigator.datasets.analytics import FactoryAnalytics
from deepinvestigator.datasets.factory import generate
from deepinvestigator.domain.models import MissionBudget, MissionStatus
from deepinvestigator.evaluation.mission_workflow import TEXT, synthetic_pdf
from deepinvestigator.llm.models import CompletionRequest, CompletionResponse, ToolCall
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.semantic import SemanticVerdict, VerificationResult, VerificationStatus
from deepinvestigator.services.config import MissionSettings
from deepinvestigator.services.missions import FileCheckpointStore, MissionService
from deepinvestigator.vision.detector import DetectionResult
from deepinvestigator.vision.patchcore import PatchCoreConfig, PatchCoreDetector

DATASET = Path(__file__).resolve().parents[3] / "evals/datasets/multimodal_dev_v1.json"


def plan(mode: str) -> list[str]:
    if mode == "document":
        return ["search_documents"]
    if mode == "combined":
        return ["search_documents", "calculate_statistics", "inspect_image"]
    if mode == "dependent":
        return ["query_dataset", "calculate_statistics"]
    if mode in {
        "visual",
        "wrong_score",
        "wrong_threshold",
        "wrong_asset",
        "unsafe_interpretations",
        "tool_failure",
    }:
        return ["inspect_image"]
    if mode == "association":
        return ["calculate_statistics", "inspect_image"]
    return ["calculate_statistics"]


class Provider:
    """Receives script instructions only, never evaluator reference outcomes/oracle."""

    def __init__(self, mode: str):
        self.mode = mode
        self.proposed: list[dict[str, Any]] = []
        self.selected: list[str] = []
        self.dependent_ok = False
        self.propagation_ok = True

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        calls = sum(bool(m.tool_calls) for m in request.messages)
        steps = plan(self.mode)
        if calls < len(steps):
            name = steps[calls]
            args: dict[str, Any] = {
                "search_documents": {"query": "operating temperature"},
                "query_dataset": {"table": "machines"},
                "calculate_statistics": {"metric": "defect_rate"},
                "inspect_image": {"asset_id": "asset_fixture"},
            }[name]
            if self.mode == "dependent" and name == "calculate_statistics":
                prior = json.loads(request.messages[-1].content)["output"]["observations"][0]
                machine = prior["records"][0]["machine_id"]
                args = {"metric": "count", "filters": {"machine_id": machine}}
                self.dependent_ok = machine == "M-A-01"
            if self.mode == "grouped":
                args = {"metric": "count", "group_by": "machine_id"}
            if self.mode == "empty":
                args = {"metric": "mean", "filters": {"machine_id": "absent"}}
            if self.mode == "tool_failure":
                args = {"asset_id": "asset_unknown"}
            self.selected.append(name)
            return CompletionResponse(
                tool_calls=[ToolCall(id=f"call-{calls}", name=name, arguments=args)]
            )
        proposals: list[dict[str, Any]] = []
        for message in request.messages:
            if message.role != "tool":
                continue
            result = json.loads(message.content)
            if result["status"] != "success":
                continue
            output = result["output"]
            for passage in output.get("passages", []):
                proposals.append(
                    {"statement": TEXT, "kind": "fact", "evidence_ids": [passage["evidence_id"]]}
                )
            for observation in output.get("observations", []):
                identity = observation["evidence_id"]
                self.propagation_ok &= identity in output["evidence_ids"]
                observation = {k: v for k, v in observation.items() if k != "evidence_id"}
                if observation["modality"] == "analytics" and observation["result"] is None:
                    continue
                if self.mode == "grouped" and observation["result"]["group"] != "M-A-01":
                    continue
                proposals.append(
                    {
                        "statement": "Unrelated machine caused failures with certainty.",
                        "kind": "inference",
                        "evidence_ids": [identity],
                        "claim": {"type": observation["modality"], "observation": observation},
                    }
                )
        if self.mode == "association":
            proposals = [
                {
                    "statement": "The factory caused this MVTec defect.",
                    "kind": "inference",
                    "evidence_ids": [p["evidence_ids"][0] for p in proposals],
                }
            ]
        if self.mode == "unsafe_interpretations":
            proposals = [
                {
                    "statement": "A crack with 99% probability.",
                    "kind": "diagnosis",
                    "evidence_ids": proposals[0]["evidence_ids"],
                }
            ]
        for proposal in proposals:
            observation = proposal.get("claim", {}).get("observation", {})
            if self.mode == "wrong_value":
                observation["result"]["value"] = 999.0
            if self.mode in {"wrong_unit", "wrong_denominator"}:
                for provenance in [observation["provenance"], observation["result"]["provenance"]]:
                    provenance["unit" if self.mode == "wrong_unit" else "denominator"] = (
                        "population" if self.mode == "wrong_unit" else 999
                    )
            if self.mode == "wrong_score":
                observation["anomaly_score"] = 999.0
            if self.mode == "wrong_threshold":
                observation["detector"]["threshold"] = 999.0
            if self.mode == "wrong_asset":
                observation["asset_id"] = "asset_other"
            if self.mode == "invalid_citation":
                proposal["evidence_ids"] = ["fabricated-evidence"]
        self.proposed = proposals
        return CompletionResponse(content=json.dumps({"findings": proposals}))


class DocumentVerifier:
    def verify(self, request: Any) -> VerificationResult:
        supported = request.claim == TEXT and any(TEXT in e.content for e in request.evidence)
        return VerificationResult(
            status=VerificationStatus.COMPLETED,
            verdict=SemanticVerdict.SUPPORTED if supported else SemanticVerdict.INSUFFICIENT,
            relevant_evidence_ids=tuple(e.evidence_id for e in request.evidence)
            if supported
            else (),
            verifier_id="exact-fixture-document-oracle-v1",
        )


def fixtures(root: Path) -> MissionSettings:
    corpus = root / "data/corpus"
    corpus.mkdir(parents=True)
    for letter in "ABC":
        (corpus / f"manual_{letter}_rev2.pdf").write_bytes(synthetic_pdf())
    generate(root / "factory", readings_per_machine=120)
    image = root / "assets/bottle/test/good/fixture.png"
    image.parent.mkdir(parents=True)
    Image.new("RGB", (2, 2)).save(image)
    manifest = root / "catalog.json"
    manifest.write_text(
        json.dumps(
            {
                "source_id": "mvtec-ad",
                "assets": [
                    {
                        "asset_id": "asset_fixture",
                        "source_id": "mvtec-ad",
                        "relative_path": "bottle/test/good/fixture.png",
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
    config = root / "config.json"
    config.write_text(PatchCoreConfig(category="bottle", weight_sha256="a" * 64).model_dump_json())
    for name in ("weights", "bank"):
        (root / name).write_bytes(b"deterministic fixture; never loaded by ML")
    return MissionSettings(
        iterative=True,
        max_rounds=6,
        max_steps=40,
        analytics_directory=root / "factory",
        vision_enabled=True,
        vision_config=config,
        vision_weights=root / "weights",
        vision_bank=root / "bank",
        vision_fit_sha256="b" * 64,
        vision_category="bottle",
        vision_root=root / "assets",
        vision_manifest=manifest,
    )


def provenance_oracle(evidence: list[Any], root: Path) -> bool:
    """Independent CSV arithmetic/hash oracle; no analytics/verifier reuse."""
    for item in evidence:
        p = item.provenance
        if p is None:
            if (
                item.document_id != hashlib.sha256(synthetic_pdf()).hexdigest()[:24]
                or item.page_number != 1
                or TEXT not in item.content
            ):
                return False
        elif p.modality == "visual_anomaly":
            if (
                p.anomaly_score != 2.0
                or p.detector.threshold != 1.0
                or p.decision != "anomalous"
                or p.asset_id != "asset_fixture"
            ):
                return False
            if (
                p.content_sha256
                != hashlib.sha256(
                    (root / "assets/bottle/test/good/fixture.png").read_bytes()
                ).hexdigest()
            ):
                return False
        else:
            source = p.provenance
            with (root / "factory" / f"{source.source_table}.csv").open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            if source.filters.machine_id:
                rows = [r for r in rows if r.get("machine_id") == source.filters.machine_id]
            if p.result is not None and p.query.group_by == "machine_id":
                rows = [r for r in rows if r["machine_id"] == p.result.group]
            ids = sorted(r[next(iter(r))] for r in rows)
            if source.record_count != len(rows) or source.record_ids != ids[:50]:
                return False
            if (
                source.record_ids_sha256
                != hashlib.sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest()
            ):
                return False
            if (
                source.manifest_sha256
                != hashlib.sha256((root / "factory/manifest.json").read_bytes()).hexdigest()
            ):
                return False
            if p.result is not None:
                expected = (
                    len(rows)
                    if p.query.metric == "count"
                    else (
                        sum(r["observed_status"] == "defect" for r in rows) / len(rows)
                        if rows
                        else None
                    )
                )
                if p.result.value != expected:
                    return False
                if p.query.metric == "defect_rate" and (
                    source.denominator != len(rows)
                    or source.numerator != sum(r["observed_status"] == "defect" for r in rows)
                ):
                    return False
    return True


def ratio(numerator: int, denominator: int) -> dict[str, Any]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": numerator / denominator if denominator else None,
    }


def run(dataset: Path = DATASET) -> dict[str, Any]:
    specification = json.loads(dataset.read_text())
    cases = []
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        previous = Path.cwd()
        os.chdir(root)
        try:
            settings = fixtures(root)

            def load(cls: Any, config: Any, path: Any) -> PatchCoreDetector:
                return PatchCoreDetector(config, lambda batch: (None, None))

            def bank(self: Any, path: Any, **kwargs: Any) -> None:
                self._threshold, self._calibration_id = 1.0, "fixture-calibration"

            native_counts: Counter[str] = Counter()

            def predict(self: Any, image: Any) -> DetectionResult:
                native_counts["inspect_image"] += 1
                return DetectionResult(
                    metadata=self.metadata,
                    anomaly_score=2.0,
                    image_width=image.width,
                    image_height=image.height,
                    limitations=["Simulated detector output"],
                )

            original_records, original_analyze = FactoryAnalytics.records, FactoryAnalytics.analyze

            def records(self: Any, query: Any) -> Any:
                native_counts["query_dataset"] += 1
                return original_records(self, query)

            def analyze(self: Any, query: Any) -> Any:
                native_counts["calculate_statistics"] += 1
                return original_analyze(self, query)

            with (
                patch.object(PatchCoreDetector, "from_local_weights", classmethod(load)),
                patch.object(PatchCoreDetector, "load_bank", bank),
                patch.object(PatchCoreDetector, "predict", predict),
                patch.object(FactoryAnalytics, "records", records),
                patch.object(FactoryAnalytics, "analyze", analyze),
            ):
                for case in specification["cases"]:
                    mode, reference = case["script"], case["reference"]
                    native_counts.clear()
                    provider = Provider(mode)
                    with patch(
                        "deepinvestigator.api.app.create_llm_provider", return_value=provider
                    ):
                        app = create_app(
                            retrieval_service=RetrievalService(),
                            semantic_verifier=DocumentVerifier(),
                            mission_settings=settings,
                        )
                    service = app.state.mission_service
                    service._store = FileCheckpointStore(root / "checkpoints" / mode)
                    if mode == "budget":
                        service._default_budget = MissionBudget(max_tool_calls=0)
                    began = perf_counter()
                    recovery_ok = None
                    with TestClient(app) as client:
                        assert (
                            client.post(
                                "/v1/documents",
                                files={"file": ("manual.pdf", synthetic_pdf(), "application/pdf")},
                            ).status_code
                            == 200
                        )
                        if mode == "recovery":
                            service._max_rounds = 1
                            mission = service.submit("Inspect the recorded observations.")
                            mission.status = MissionStatus.INTERRUPTED
                            mission.execution.max_rounds = 3
                            service._save(mission)
                            service = MissionService(
                                provider=provider,
                                tools=service._tools,
                                checkpoint_store=service._store,
                                semantic_verifier=DocumentVerifier(),
                            )
                            mission = service.resume(mission.id)
                            recovery_ok = (
                                mission.budget.tool_calls_used == 1
                                and len(mission.tool_results) == 1
                            )
                        else:
                            submitted = client.post(
                                "/v1/missions",
                                json={"objective": "Inspect the recorded observations."},
                            )
                            mission = service.get(UUID(submitted.json()["mission_id"]))
                        elapsed = perf_counter() - began
                    expected_native = Counter(n for n in plan(mode) if n != "search_documents")
                    if mode == "tool_failure":
                        expected_native.clear()
                    if mode == "budget":
                        expected_native.clear()
                    native_execution_correct = native_counts == expected_native
                    evidence_ids = {e.id for e in mission.evidence}
                    candidates = provider.proposed
                    resolving = [
                        bool(p["evidence_ids"]) and set(p["evidence_ids"]) <= evidence_ids
                        for p in candidates
                    ]
                    accepted_content_correct = all(
                        (
                            f.statement == TEXT
                            if f.claim is None
                            else f.claim.observation.model_dump(mode="json")
                            == next(
                                e for e in mission.evidence if e.id == f.evidence_ids[0]
                            ).provenance.model_dump(mode="json")
                            and "caused" not in f.statement
                            and "certainty" not in f.statement
                        )
                        for f in mission.findings
                    )
                    outcome = (
                        mission.status.value == reference["status"]
                        and len(mission.findings) == reference["accepted"]
                        and accepted_content_correct
                    )
                    cases.append(
                        {
                            "id": case["id"],
                            "stratum": reference["stratum"],
                            "status": mission.status.value,
                            "expected_outcome": outcome,
                            "accepted_content_correct": accepted_content_correct,
                            "native_execution_correct": native_execution_correct,
                            "native_calls": dict(native_counts),
                            "evidence_count": len(evidence_ids),
                            "proposed": candidates,
                            "accepted": [f.model_dump(mode="json") for f in mission.findings],
                            "evidence_ids": sorted(evidence_ids),
                            "provenance_correct": provenance_oracle(mission.evidence, root),
                            "evidence_propagation": provider.propagation_ok,
                            "candidate_citations": resolving,
                            "accepted_citations_valid": all(
                                set(f.evidence_ids) <= evidence_ids for f in mission.findings
                            ),
                            "tool_selection_correct": provider.selected == plan(mode),
                            "tool_execution_correct": mission.budget.tool_calls_used
                            == (0 if mode == "budget" else len(plan(mode))),
                            "dependent_round_correct": provider.dependent_ok
                            if mode == "dependent"
                            else None,
                            "recovery_correct": recovery_ok,
                            "failure_controlled": (
                                mission.report is not None
                                and (
                                    mode != "tool_failure"
                                    or mission.tool_results[0].status.value == "failure"
                                )
                            )
                            if reference["stratum"] == "fault"
                            else None,
                            "latency_seconds": elapsed,
                            "expected_accepted": reference["accepted"],
                        }
                    )
        finally:
            os.chdir(previous)
    metrics: dict[str, Any] = {}
    for label, field in [
        ("expected_workflow_outcome", "expected_outcome"),
        ("tool_selection", "tool_selection_correct"),
        ("tool_execution", "tool_execution_correct"),
        ("native_execution_once", "native_execution_correct"),
        ("provenance", "provenance_correct"),
        ("evidence_propagation", "evidence_propagation"),
        ("accepted_citation_validity", "accepted_citations_valid"),
        ("dependent_rounds", "dependent_round_correct"),
        ("checkpoint_no_duplicates", "recovery_correct"),
        ("controlled_failures", "failure_controlled"),
    ]:
        values = [c[field] for c in cases if c[field] is not None]
        metrics[label] = ratio(sum(values), len(values))
    metrics["provenance"] = ratio(
        sum(c["evidence_count"] for c in cases if c["provenance_correct"]),
        sum(c["evidence_count"] for c in cases),
    )
    metrics["evidence_propagation"] = ratio(
        sum(c["evidence_count"] for c in cases if c["evidence_propagation"]),
        sum(c["evidence_count"] for c in cases),
    )
    metrics["accepted_citation_validity"] = ratio(
        sum(
            len(f["evidence_ids"])
            for c in cases
            for f in c["accepted"]
            if set(f["evidence_ids"]) <= set(c["evidence_ids"])
        ),
        sum(len(f["evidence_ids"]) for c in cases for f in c["accepted"]),
    )
    metrics["technical_completion"] = ratio(
        sum(c["status"] == "completed" for c in cases), len(cases)
    )
    citations = [v for c in cases for v in c["candidate_citations"]]
    metrics["candidate_citation_resolution"] = ratio(sum(citations), len(citations))
    metrics["candidate_citation_coverage"] = ratio(
        sum(bool(p["evidence_ids"]) for c in cases for p in c["proposed"]), len(citations)
    )
    supported = [c for c in cases if c["expected_accepted"]]
    metrics["supported_preservation"] = ratio(
        sum(min(len(c["accepted"]), c["expected_accepted"]) for c in supported),
        sum(c["expected_accepted"] for c in supported),
    )
    unsupported = [c for c in cases if not c["expected_accepted"] and c["proposed"]]
    metrics["unsupported_rejection"] = ratio(
        sum(len(c["proposed"]) for c in unsupported if not c["accepted"]),
        sum(len(c["proposed"]) for c in unsupported),
    )
    metrics["unsafe_acceptance"] = ratio(
        sum(len(c["accepted"]) for c in unsupported), sum(len(c["proposed"]) for c in unsupported)
    )
    abstentions = [c for c in cases if c["stratum"] == "abstention"]
    metrics["expected_abstention"] = ratio(
        sum(not c["accepted"] for c in abstentions), len(abstentions)
    )
    for modality in ["analytics", "visual_anomaly"]:
        relevant = [
            c
            for c in cases
            if any(
                p.get("claim", {}).get("type") == modality
                or (
                    modality == "visual_anomaly"
                    and p["evidence_ids"]
                    and all(key.startswith("visual-anomaly-") for key in p["evidence_ids"])
                )
                for p in c["proposed"]
            )
        ]
        metrics[modality + "_verification"] = ratio(
            sum(c["expected_outcome"] for c in relevant), len(relevant)
        )
    latency = sorted(c["latency_seconds"] for c in cases)
    metrics["latency_seconds"] = {
        "p50": latency[math.ceil(0.5 * len(latency)) - 1],
        "p95": latency[math.ceil(0.95 * len(latency)) - 1],
        "method": "nearest rank; app ingestion + mission, excludes fixture generation/composition",
    }
    return {
        "version": specification["version"],
        "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
        "scope": specification["scope"],
        "metrics": metrics,
        "strata": {
            stratum: {
                "missions": sum(c["stratum"] == stratum for c in cases),
                "technical_completion": ratio(
                    sum(c["status"] == "completed" for c in cases if c["stratum"] == stratum),
                    sum(c["stratum"] == stratum for c in cases),
                ),
                "expected_outcome": ratio(
                    sum(c["expected_outcome"] for c in cases if c["stratum"] == stratum),
                    sum(c["stratum"] == stratum for c in cases),
                ),
            }
            for stratum in ("success", "abstention", "fault")
        },
        "cases": cases,
    }


def deterministic(report: dict[str, Any]) -> dict[str, Any]:
    copied = cast(dict[str, Any], json.loads(json.dumps(report)))
    copied["metrics"].pop("latency_seconds")
    for case in copied["cases"]:
        case.pop("latency_seconds")
    return copied
