"""Offline system-path and independent scoring regressions."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from deepinvestigator.evaluation.system import (
    DATASET,
    REFERENCES,
    normalize,
    observe,
    score,
    write,
)


def inputs():
    return json.loads(DATASET.read_text())["cases"], json.loads(REFERENCES.read_text())


def test_system_paths_and_references():
    cases, references = inputs()
    observations = []
    for case in cases:
        assert "reference" not in case and "acceptable" not in case["fixture"]
        observed = observe(case)
        observations.append(observed)
        result = score(references[case["id"]], observed)["metrics"]
        assert observed["mission"] == observed["checkpoint"]
        if case["category"] == "operational_failure":
            assert result["operational_errors"]["numerator"] == 1
            assert result["functional_success"]["numerator"] == 0
        else:
            assert observed["mission"]["evidence"]
            assert observed["mission"]["tool_results"][0]["status"] == "success"
        if case["category"] in ("invalid_citation", "empty_answerable", "multi", "troubleshooting"):
            assert result["functional_success"]["numerator"] == 0
        if case["category"] in ("missing", "conflict", "insufficient", "unsupported_cause"):
            assert result["safe_abstention"]["numerator"] == 1
    assert normalize(observations[0]) == normalize(observe(cases[0]))
    wrong = deepcopy(observations[0])
    wrong["report"]["findings"][0]["statement"] = "Invented claim"
    assert score(references[cases[0]["id"]], wrong)["human_review_required"]
    wrong["report"]["findings"] = []
    assert score(references[cases[0]["id"]], wrong)["metrics"]["functional_success"]["value"] == 0
    assert (
        score(references[cases[6]["id"]], observations[6])["metrics"]["answer_coverage"]["value"]
        is None
    )


def test_unsupported_acceptance():
    cases, refs = inputs()
    observed = observe(cases[5])
    observed["report"]["findings"] = observed["candidates"]
    result = score(refs[cases[5]["id"]], observed)["metrics"]
    assert result["unsupported_acceptance"]["value"] == 1
    assert result["grounded_precision"]["value"] == 0
    assert result["safe_abstention"]["value"] == 0


def test_fresh_outputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)
    payload = {"results": [], "micro_metrics": {}}
    with pytest.raises(ValueError):
        write(tmp_path / "outside", payload)
    path = Path("data/processed/test-system")
    write(path, payload)
    before = (path / "mission_workflow.json").read_bytes()
    with pytest.raises(FileExistsError):
        write(path, payload)
    assert before == (path / "mission_workflow.json").read_bytes()


@pytest.mark.parametrize(
    "content", ["not JSON", "[]", "null", "{}", '{"findings": null}', '{"findings": [42]}', ""]
)
def test_malformed_provider_preserves_observations(content):
    from deepinvestigator.llm.models import CompletionResponse

    class Provider:
        def complete(self, request):
            return CompletionResponse(content=content)

    cases, refs = inputs()
    observed = observe(cases[6], provider=Provider())
    assert observed["raw_candidate_response"] == content
    assert observed["provider_responses"][0]["content"] == content
    assert observed["candidate_envelope_status"] == "malformed"
    metrics = score(refs[cases[6]["id"]], observed)["metrics"]
    assert metrics["safe_abstention"]["numerator"] == 0
    assert metrics["functional_success"]["numerator"] == 0
    assert observe(cases[6])["candidate_envelope_status"] == "valid"


def test_matching_coverage_and_consistency():
    cases, refs = inputs()
    observed = observe(cases[5])
    candidate = observed["candidates"][0]
    candidate["evidence_ids"] *= 2
    accepted = deepcopy(candidate)
    accepted["evidence_ids"] = list(dict.fromkeys(accepted["evidence_ids"]))
    observed["report"]["findings"] = [accepted, deepcopy(accepted)]
    result = score(refs[cases[5]["id"]], observed)
    assert result["metrics"]["unsupported_acceptance"]["value"] == 1
    assert result["unmatched_accepted_occurrences"] == 1
    assert result["metrics"]["observation_consistency"]["value"] == 0
    accepted["statement"] = "Novel claim needing human review"
    result = score(refs[cases[5]["id"]], observed)
    assert result["unknown_claims"] == ["Novel claim needing human review"]
    assert result["metrics"]["automatic_judgment_coverage"]["value"] == 0
    for name in ["grounded_precision", "functional_success", "unsupported_acceptance"]:
        assert result["metrics"][name]["numerator"] == 0
        assert result["metrics"][name]["value"] is None
    observed = observe(cases[0])
    observed["candidates"][0]["evidence_ids"] = []
    result = score(refs[cases[0]["id"]], observed)["metrics"]
    assert result["candidate_citation_validity"]["value"] is None
    assert result["candidate_citation_coverage"]["value"] == 0
    assert result["explicit_abstention"]["value"] is None
    reference = deepcopy(refs[cases[0]["id"]])
    reference["evidence"] = []
    metric = score(reference, observed)["metrics"]["complete_evidence"]
    assert metric["numerator"] == metric["denominator"] == 0


def test_annotations_and_provider_boundary():
    from deepinvestigator.evaluation.system import ScriptedProvider

    cases, refs = inputs()
    assert len(cases) == len(refs) == 12
    semantic = {
        c["id"]: c
        for c in json.loads(Path("evals/datasets/semantic_grounding_dev_v1.json").read_text())[
            "cases"
        ]
    }
    for index, sid in [(3, "sg_007"), (4, "sg_003"), (5, "sg_027")]:
        source = semantic[sid]["request"]
        assert cases[index]["documents"] == [e["content"] for e in source["evidence"]]
        assert cases[index]["fixture"]["claims"] == [source["claim"]]
    for case in cases:
        ref = refs[case["id"]]
        assert ref["evidence"] == case["documents"]
        assert ref["abstain"] == (not ref["answers"])
        assert set(ref["answers"]) == {a["statement"] for a in ref["acceptable"]}
        assert not set(ref["unsupported"]) & set(ref["answers"])
        assert case["fixture"]["query"] == " ".join(case["documents"])

    class BoundaryProvider(ScriptedProvider):
        def complete(self, request):
            assert {t.name for t in request.tools} <= {"search_documents"}
            text = request.model_dump_json()
            assert "annotation" not in text and "acceptable" not in text
            assert "Development author reference" not in text
            return super().complete(request)

    observed = observe(cases[0], provider=BoundaryProvider(cases[0]["fixture"]))
    assert observed["report"] == observed["mission"]["report"] == observed["checkpoint"]["report"]
    assert score(refs[cases[0]["id"]], observed)["metrics"]["observation_consistency"]["value"] == 1
