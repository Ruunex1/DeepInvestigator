"""Synthetic integrity checks and RAM-gate regression, without any backbone."""

import json
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image


def pilot():
    return runpy.run_path(
        str(Path(__file__).resolve().parents[2] / "scripts/run_vision_cpu_pilot.py")
    )


def test_insufficient_ram_exits_before_backbone(tmp_path, monkeypatch):
    namespace = pilot()
    scope = namespace["main"].__globals__
    weights = tmp_path / "weights"
    weights.write_bytes(b"fixture")
    output = tmp_path / "fresh"
    monkeypatch.setattr("sys.argv", ["pilot", "--weights", str(weights), "--output", str(output)])
    monkeypatch.setitem(scope, "runtime", lambda _: {"fixture": True})
    monkeypatch.setitem(scope, "integrity", lambda _: {"passed": True})
    monkeypatch.setitem(scope, "memory", lambda: {"available_bytes": 6 * 1024**3 - 1})
    monkeypatch.setattr(
        scope["hashlib"],
        "file_digest",
        lambda *args: SimpleNamespace(hexdigest=lambda: "f37072fd" + "0" * 56),
    )
    namespace["main"]()
    report = json.loads((output / "pilot.json").read_text())
    assert report["status"] == "blocked_insufficient_ram_no_inference"
    assert "timings" not in report
    assert not (output / "bank.npz").exists()


def test_integrity_detects_missing_orphan_and_duplicate(tmp_path):
    pytest.importorskip("numpy")
    for index, category in enumerate(("bottle", "cable", "metal_nut")):
        for split, label, value in (("train", "good", 10 + index), ("test", "defect", 20 + index)):
            path = tmp_path / category / split / label / "000.png"
            path.parent.mkdir(parents=True)
            Image.new("L", (3, 3), value).save(path)
        mask = tmp_path / category / "ground_truth/defect/000_mask.png"
        mask.parent.mkdir(parents=True)
        Image.new("L", (3, 3), 255).save(mask)
    audit = pilot()["integrity"]
    assert audit(tmp_path)["passed"]
    (tmp_path / "bottle/ground_truth/defect/000_mask.png").unlink()
    Image.new("L", (2, 2), 3).save(tmp_path / "cable/ground_truth/defect/000_mask.png")
    Image.new("L", (3, 3), 255).save(tmp_path / "metal_nut/ground_truth/defect/orphan.png")
    duplicate = tmp_path / "bottle/test/good/000.png"
    duplicate.parent.mkdir()
    duplicate.write_bytes((tmp_path / "bottle/train/good/000.png").read_bytes())
    report = audit(tmp_path)
    assert not report["passed"]
    assert report["categories"]["bottle"]["missing_masks"]
    assert report["categories"]["cable"]["errors"]
    assert report["categories"]["metal_nut"]["orphan_masks"]
    assert report["cross_split_sha256_duplicates"]
