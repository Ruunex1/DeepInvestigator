"""Offline native baseline publisher verification and output safety."""

import importlib.util
import json
import os
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest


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
def historical_root(publisher, tmp_path_factory: pytest.TempPathFactory) -> Path:
    source = Path.cwd()
    root = tmp_path_factory.mktemp("historical-publisher") / "checkout"
    # Share local Git objects; do not use the network or change the calling checkout.
    publisher._git(source, "clone", "--shared", "--no-checkout", str(source), str(root))
    publisher._git(root, "-c", "core.autocrlf=false", "checkout", "--detach", publisher.REVISION)
    return root


@pytest.fixture(scope="module")
def reports(publisher, historical_root: Path):
    evaluator = historical_root / "src/deepinvestigator/evaluation/native_workflow.py"
    spec = importlib.util.spec_from_file_location("historical_native_workflow", evaluator)
    assert spec is not None and spec.loader is not None
    historical = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(historical)
    with pytest.MonkeyPatch.context() as patch:
        # Route the publisher to the historical evaluator, not a forged module path.
        for name in ("aggregate_metrics", "normalize", "score"):
            patch.setattr(publisher, name, getattr(historical, name))
        patch.setattr(publisher, "native_workflow", historical)
        output = historical_root.parent / "historical-reports.json"
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(historical_root / "src")
        environment["PYTHONNOUSERSITE"] = "1"
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        code = (
            "import json, sys; "
            "from pathlib import Path; "
            "import deepinvestigator.evaluation.native_workflow as workflow; "
            "root = Path.cwd().resolve(); "
            "assert Path(workflow.__file__).resolve() == "
            "root / 'src/deepinvestigator/evaluation/native_workflow.py'; "
            "Path(sys.argv[1]).write_text(json.dumps([workflow.run(), workflow.run()]), "
            "encoding='utf-8')"
        )
        subprocess.run(
            [sys.executable, "-P", "-c", code, str(output)],
            cwd=historical_root,
            env=environment,
            check=True,
            capture_output=True,
        )
        first, second = json.loads(output.read_text(encoding="utf-8"))
        yield first, second


def test_valid_reports_verify_independent_cases(publisher, reports, historical_root: Path) -> None:
    first, second = reports
    assert publisher.verify_reports(first, second, historical_root) is first


def test_current_manifest_fingerprint_is_rejected(
    publisher, reports, historical_root: Path
) -> None:
    first, second = deepcopy(reports)
    manifest = historical_root / "pyproject.toml"
    historical = manifest.read_bytes()
    changed = historical + b"\n# Simulated later dependency manifest\n"
    for report in (first, second):
        report["provenance"]["source_sha256"]["pyproject.toml"] = publisher._digest(changed)
    with pytest.raises(ValueError, match="Source fingerprint does not match"):
        publisher.verify_reports(first, second, historical_root)

    # Even correct report fingerprints must not authorize a changed checkout.
    try:
        manifest.write_bytes(changed)
        with pytest.raises(ValueError, match="Malformed or unverifiable evaluation report"):
            publisher.verify_reports(*reports, historical_root)
    finally:
        manifest.write_bytes(historical)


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
def test_invalid_reports_are_rejected(
    publisher, reports, mutation: str, historical_root: Path
) -> None:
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
        publisher.verify_reports(first, second, historical_root)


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
