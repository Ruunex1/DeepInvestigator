"""Portability without altering frozen loaders, expected hashes or original files."""

import hashlib
from pathlib import Path

import pytest

from deepinvestigator.evaluation import evidence_safety_runner, evidence_safety_v2_runner
from deepinvestigator.evaluation.text_provenance import HistoricalLFTextPath


@pytest.mark.parametrize("runner", [evidence_safety_runner, evidence_safety_v2_runner])
def test_frozen_text_checkout_portability_and_content_rejection(tmp_path, runner):
    relative = "evals/datasets/semantic_evidence_safety_dev_v1.json"
    canonical = HistoricalLFTextPath(relative).read_bytes()
    target = tmp_path / relative
    target.parent.mkdir(parents=True)
    crlf = canonical.replace(b"\n", b"\r\n")
    target.write_bytes(crlf)
    assert hashlib.sha256(crlf).hexdigest() != runner.CHALLENGE_SHA256
    # The unmodified raw-byte loader still rejects CRLF when no text view is requested.
    with pytest.raises(ValueError, match="SHA-256"):
        runner.load_challenge(target)
    dataset, digest = runner.load_challenge(HistoricalLFTextPath(target))
    assert len(dataset.cases) == 30 and digest == runner.CHALLENGE_SHA256
    assert target.read_bytes() == crlf  # no rewrite, even of this temporary fixture
    target.write_bytes(crlf + b" ")
    with pytest.raises(ValueError, match="SHA-256"):
        runner.load_challenge(HistoricalLFTextPath(target))


@pytest.mark.parametrize("name", ["artifact.bin", "raw-report.json", "source.py"])
def test_nonallowlisted_byte_contracts_are_not_normalized(tmp_path: Path, name: str):
    target = tmp_path / name
    raw = b"opaque\r\nbytes\x00\xff"
    target.write_bytes(raw)
    with pytest.raises(ValueError, match="approved"):
        HistoricalLFTextPath(target).read_bytes()
    assert target.read_bytes() == raw


def test_lone_cr_and_utf8_are_not_silently_normalized(tmp_path):
    target = tmp_path / "docs/branch-reports/m5-r3b5b-a-evidence-safety-design.md"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"first\r\nsecond\rthird\n")
    assert HistoricalLFTextPath(target).read_bytes() == b"first\nsecond\rthird\n"
    target.write_bytes(b"\xff\r\n")
    with pytest.raises(UnicodeDecodeError):
        HistoricalLFTextPath(target).read_bytes()
