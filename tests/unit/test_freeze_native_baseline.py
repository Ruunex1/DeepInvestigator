"""Offline native baseline publisher verification and output safety."""

import importlib.util
import json
import os
import subprocess
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from deepinvestigator.evaluation.native_workflow import run


@pytest.fixture(scope="module")
def publisher():
    spec = importlib.util.spec_from_file_location(
        "native_publisher", Path("scripts/freeze_native_mission_workflow_baseline.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def reports(publisher) -> tuple[dict[str, Any], dict[str, Any]]:
    # Synthetic test provenance; generated case data still traverses the actual native workflow.
    first, second = run(), run()
    revision_inputs = set(publisher._revision_inputs(Path.cwd()))
    for report in (first, second):
        report["provenance"]["base_revision"] = publisher.REVISION
        report["provenance"]["source_dirty"] = False
        report["provenance"]["source_sha256"] = {
            path: digest
            for path, digest in report["provenance"]["source_sha256"].items()
            if path in revision_inputs
        }
    return first, second


def test_valid_reports_verify_independent_cases(publisher, reports) -> None:
    first, second = reports
    assert publisher.verify_reports(first, second, Path.cwd()) is first


@pytest.mark.parametrize(
    "mutation",
    [
        "different",
        "fingerprint",
        "extra_source",
        "dirty",
        "revision",
        "protocol",
        "dataset",
        "missing_case",
        "missing_observation",
        "missing_metric",
        "duplicated_run",
    ],
)
def test_invalid_reports_are_rejected(publisher, reports, mutation: str) -> None:
    first, second = deepcopy(reports)
    if mutation == "different":
        second["results"][0]["status"] = "failed"
    elif mutation == "fingerprint":
        for report in (first, second):
            report["provenance"]["source_sha256"][publisher.DATASET] = "0" * 64
    elif mutation == "extra_source":
        for report in (first, second):
            report["provenance"]["source_sha256"]["unexpected.py"] = "0" * 64
    elif mutation == "dirty":
        for report in (first, second):
            report["provenance"]["source_dirty"] = True
    elif mutation == "revision":
        for report in (first, second):
            report["provenance"]["base_revision"] = "0" * 40
    elif mutation == "protocol":
        for report in (first, second):
            report["protocol"] = "other"
    elif mutation == "dataset":
        for report in (first, second):
            report["dataset_version"] = "other"
    elif mutation == "missing_case":
        for report in (first, second):
            report["results"].pop()
    elif mutation == "missing_observation":
        for report in (first, second):
            del report["results"][0]["observed"]["native_results_before_validation"]
    elif mutation == "missing_metric":
        for report in (first, second):
            del report["micro_metrics"]["evidence_propagation"]
    else:
        second = deepcopy(first)
    with pytest.raises(ValueError):
        publisher.verify_reports(first, second, Path.cwd())


def test_publication_requires_approval_and_never_overwrites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, publisher, reports
) -> None:
    folder = tmp_path / "data" / "processed"
    folder.mkdir(parents=True)
    (tmp_path / "evals" / "reports").mkdir(parents=True)
    a, b = folder / "a.json", folder / "b.json"
    first, second = reports
    a.write_text(json.dumps(first), encoding="utf-8")
    b.write_text(json.dumps(second), encoding="utf-8")
    monkeypatch.setattr(publisher, "verify_reports", lambda one, two, root: one)
    with pytest.raises(ValueError, match="approval"):
        publisher.publish(a, b, tmp_path, approved=False)
    with pytest.raises(ValueError, match="distinct"):
        publisher.publish(a, a, tmp_path, approved=True)
    with pytest.raises(ValueError, match="traversal"):
        publisher.publish(folder / ".." / "processed" / "a.json", b, tmp_path, approved=True)
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="under"):
        publisher.publish(outside, b, tmp_path, approved=True)
    destination = publisher.publish(a, b, tmp_path, approved=True)
    before = destination.read_bytes()
    assert b"Operating temperature limit is 80 degrees." not in before
    with pytest.raises(FileExistsError):
        publisher.publish(a, b, tmp_path, approved=True)
    assert destination.read_bytes() == before


@pytest.mark.skipif(os.name != "nt", reason="Windows junction test")
def test_publication_rejects_junction_alias(tmp_path: Path, publisher) -> None:
    processed = tmp_path / "data" / "processed"
    processed.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(processed / "alias"), str(outside)],
        capture_output=True,
        check=False,
    )
    if result.returncode:
        pytest.skip("junction creation unavailable")
    with pytest.raises(ValueError, match="Linked paths"):
        publisher.publish(
            processed / "alias" / "a.json", processed / "b.json", tmp_path, approved=True
        )
