"""Offline contract and annotation isolation tests; no semantic model is evaluated."""

import json
import re
from collections import Counter
from pathlib import Path

import pytest
from pydantic import ValidationError

from deepinvestigator.evaluation.semantic_dataset import SemanticDataset, load_semantic_dataset
from deepinvestigator.semantic import (
    EvidenceExcerpt,
    ScriptedVerifier,
    SemanticVerdict,
    VerificationRequest,
    VerificationResult,
    VerificationStatus,
    validate_verification,
)


def test_dataset_is_development_only_balanced_and_covers_required_cases() -> None:
    dataset = load_semantic_dataset(Path("evals/datasets/semantic_grounding_dev_v1.json"))
    assert len(dataset.cases) == 36
    assert Counter(case.reference.verdict for case in dataset.cases) == {
        SemanticVerdict.SUPPORTED: 12,
        SemanticVerdict.CONTRADICTED: 12,
        SemanticVerdict.INSUFFICIENT: 12,
    }
    categories = {case.category for case in dataset.cases}
    assert {
        "direct_support",
        "paraphrase",
        "numeric_contradiction",
        "incorrect_units",
        "negation",
        "component_identity",
        "unsupported_causality",
        "unsupported_recommendation",
        "partial_support",
        "multi_passage",
        "conflicting_evidence",
        "missing_information",
        "ambiguous",
        "instruction_content",
    } <= categories
    assert all(case.split == "development" for case in dataset.cases)
    ids = [evidence.evidence_id for case in dataset.cases for evidence in case.request.evidence]
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"ev_[0-9a-f]{16}", evidence_id) for evidence_id in ids)


def test_reference_never_enters_verifier_input() -> None:
    dataset = load_semantic_dataset(Path("evals/datasets/semantic_grounding_dev_v1.json"))
    for case in dataset.cases:
        payload = case.verifier_input().model_dump(mode="json")
        assert set(payload) == {"claim", "evidence"}
        assert "reference" not in payload and "rationale" not in payload
        assert case.reference.rationale not in json.dumps(payload)
        assert case.id not in json.dumps(payload)
    case = dataset.cases[0]
    contaminated = case.request.model_dump() | {"reference": case.reference.model_dump()}
    with pytest.raises(ValidationError):
        VerificationRequest.model_validate(contaminated)


def test_invalid_dataset_duplicate_and_reference_are_rejected() -> None:
    raw = json.loads(
        Path("evals/datasets/semantic_grounding_dev_v1.json").read_text(encoding="utf-8")
    )
    raw["cases"].append(raw["cases"][0])
    with pytest.raises(ValidationError):
        SemanticDataset.model_validate(raw)
    raw["cases"].pop()
    original_evidence = raw["cases"][0]["request"]["evidence"]
    raw["cases"][0]["reference"]["verdict"] = "supported"
    raw["cases"][0]["request"]["evidence"] = []
    with pytest.raises(ValidationError):
        SemanticDataset.model_validate(raw)
    raw["cases"][0]["request"]["evidence"] = original_evidence
    raw["cases"][0]["reference"]["verdict"] = "invented"
    with pytest.raises(ValidationError):
        SemanticDataset.model_validate(raw)


def test_operational_failure_is_distinct_from_semantic_insufficiency() -> None:
    unavailable = VerificationResult(
        status="unavailable", verifier_id="fixture", diagnostic="timeout"
    )
    assert unavailable.verdict is None
    insufficient = VerificationResult(
        status="completed", verdict="insufficient_evidence", verifier_id="fixture"
    )
    assert insufficient.status is VerificationStatus.COMPLETED
    with pytest.raises(ValidationError):
        VerificationResult(status="error", verdict="supported", verifier_id="fixture")
    with pytest.raises(ValidationError):
        VerificationResult(status="unavailable", verdict="supported", verifier_id="fixture")
    with pytest.raises(ValidationError):
        VerificationResult(status="completed", verdict="supported", verifier_id="fixture")


def test_multi_passage_and_unknown_ids() -> None:
    request = VerificationRequest(
        claim="A and B",
        evidence=(
            EvidenceExcerpt(evidence_id="a", content="A"),
            EvidenceExcerpt(evidence_id="b", content="B"),
        ),
    )
    result = VerificationResult(
        status="completed",
        verdict="supported",
        relevant_evidence_ids=("a", "b"),
        verifier_id="scripted-v1",
    )
    assert ScriptedVerifier([result]).verify(request) == result
    invalid = VerificationResult(
        status="completed",
        verdict="supported",
        relevant_evidence_ids=("unknown",),
        verifier_id="scripted-v1",
    )
    with pytest.raises(ValueError, match="outside"):
        validate_verification(request, invalid)
    empty_request = VerificationRequest(claim="Claim", evidence=())
    with pytest.raises(ValueError, match="outside"):
        validate_verification(empty_request, result)
    with pytest.raises(ValidationError):
        VerificationRequest(claim="test", evidence=(request.evidence[0], request.evidence[0]))
