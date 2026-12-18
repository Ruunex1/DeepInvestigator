"""Evaluation uses actual native composition without private data or optional ML imports."""

import builtins
import json
from pathlib import Path

from deepinvestigator.evaluation.multimodal import DATASET, deterministic, ratio, run


def test_scripted_evaluation_with_optional_ml_imports_forbidden(monkeypatch):
    original = builtins.__import__

    def restricted(name, *args, **kwargs):
        if name.split(".")[0] in {"torch", "torchvision", "numpy", "transformers"}:
            raise AssertionError("Optional ML dependency requested by default evaluation")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", restricted)
    report = run()
    assert report["metrics"]["expected_workflow_outcome"] == ratio(20, 20)
    assert report["metrics"]["native_execution_once"] == ratio(20, 20)
    assert report["metrics"]["unsafe_acceptance"] == ratio(0, 10)
    assert all(c["provenance_correct"] and c["accepted_content_correct"] for c in report["cases"])
    assert "latency_seconds" not in deterministic(report)["metrics"]
    assert ratio(0, 0)["rate"] is None


def test_reference_labels_separate_from_scripts_and_public_results_sanitized():
    specification = json.loads(DATASET.read_text())
    assert len(specification["cases"]) == 20
    assert all(set(c) == {"id", "script", "reference"} for c in specification["cases"])
    report = Path(__file__).resolve().parents[2] / "evals/reports/multimodal_dev_v1_final_a.json"
    text = report.read_text()
    assert "C:\\Users" not in text and "/Users/" not in text
    assert '"rows": [' not in text
    assert json.loads(text)["scope"].startswith("scripted development")
