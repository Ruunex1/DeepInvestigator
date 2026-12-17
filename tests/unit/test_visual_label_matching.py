from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from test_visual_observation_benchmark import Worker, fixture

from deepinvestigator.evaluation.visual_label_matching import label_agreement_metrics, match_labels
from deepinvestigator.vision.detector import fingerprint


def content(text: str, **changes: Any) -> dict[str, Any]:
    return {"status": "observed", "description": text, "observations": [], **changes}


@pytest.mark.parametrize(
    ("text", "object_name", "defect"),
    [
        ("A bottle has contamination.", "bottle", "contamination"),
        ("A cable with a bent wire.", "cable", "bent_wire"),
        ("A scratched metal nut.", "metal_nut", "scratch"),
        ("The bottle is broken.", "bottle", None),  # no inferred break size
        ("No bottle is visible.", None, None),
        ("A bottle. There is no contamination.", "bottle", None),
        ("A bottle might be contaminated.", None, None),
        ("A bottle or cable is visible.", None, None),
        ("A cable with cut inner insulation and missing wire.", "cable", None),
        ("A bottleneck.", None, None),
        ("A bottle free of contamination.", None, None),
        ("A bottle appears contaminated.", None, None),
        ("A nut.", None, None),  # intentionally ambiguous noun
    ],
)
def test_conservative_matching(text: str, object_name: str | None, defect: str | None) -> None:
    result = match_labels(content(text))
    assert result["object"] == object_name and result["defect"] == defect


def test_abstention_uncertainty_and_no_label_leakage() -> None:
    assert match_labels(content("A contaminated bottle.", status="abstained"))["object"] is None
    row = content(
        "An object.", observations=[{"text": "A contaminated bottle.", "uncertainty": "uncertain"}]
    )
    assert match_labels(row)["object"] is None
    # Evaluator labels are not consulted to fill a missing object or defect prediction.
    metrics = label_agreement_metrics(
        [
            {
                "category": "bottle",
                "anomalous": True,
                "defect_type": "contamination",
                "result": {"content": row},
            }
        ]
    )
    assert metrics["object_coverage"] == metrics["defect_type_coverage"] == 0
    assert metrics["object_agreement_matched"] is None


def test_agreement_denominators_include_unmatched_and_wrong_categories() -> None:
    rows = [
        {
            "category": "bottle",
            "anomalous": True,
            "defect_type": "contamination",
            "result": {"content": content("A contaminated bottle.")},
        },
        {
            "category": "cable",
            "anomalous": True,
            "defect_type": "missing_wire",
            "result": {"content": content("A contaminated bottle.")},
        },
        {
            "category": "cable",
            "anomalous": True,
            "defect_type": "missing_wire",
            "result": {"content": content("An object.")},
        },
        {
            "category": "metal_nut",
            "anomalous": False,
            "defect_type": "good",
            "result": {"content": content("A scratched metal nut.")},
        },
    ]
    metrics = label_agreement_metrics(rows)
    assert metrics["object_coverage"] == 0.75
    assert metrics["object_agreement_matched"] == metrics["defect_type_coverage"] == 2 / 3
    assert metrics["defect_type_agreement_matched"] == 0.5
    assert metrics["defect_type_agreement_anomalous_scheduled"] == 1 / 3
    assert metrics["normal_positive_defect_assertion_rate"] == 1
    assert label_agreement_metrics([])["object_coverage"] is None


@pytest.mark.parametrize("automatic_only", [False, True])
def test_cli_reference_gate_and_automatic_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, automatic_only: bool
) -> None:
    spec = importlib.util.spec_from_file_location(
        "visual_cli", "scripts/run_visual_observation_benchmark.py"
    )
    assert spec and spec.loader
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    frozen, _ = fixture(tmp_path / "data/raw/mvtec_ad")
    frozen = frozen.model_copy(update={"version": "visual-observations-v2-auto"})
    package = tmp_path / "data/processed/package"
    package.mkdir(parents=True)
    (package / "sample.private.json").write_text(frozen.model_dump_json())
    (package / "identity.json").write_text(
        json.dumps({"freeze_id": fingerprint(frozen.model_dump(mode="json"))})
    )
    worker = Worker()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "SOURCE_FILES", ())
    monkeypatch.setattr(cli, "VisualWorker", lambda *args: worker)
    args = ["benchmark", "run", "--package", str(package)]
    if automatic_only:
        args.append("--automatic-only")
    monkeypatch.setattr(sys, "argv", args)
    if automatic_only:
        cli.main()
        summaries = list((package / "runs").glob("*/summary.json"))
        assert len(summaries) == 1 and worker.calls == 30
        summary = json.loads(summaries[0].read_text())
        assert summary["human_semantic_metrics"] == "not_evaluated"
        assert summary["metrics"]["lexical_label_agreement"]["object_coverage"] == 0
        assert not list((package / "runs").glob("*/references.frozen.private.json"))
    else:
        with pytest.raises(SystemExit):
            cli.main()
        assert worker.calls == 0 and not (package / "runs").exists()
