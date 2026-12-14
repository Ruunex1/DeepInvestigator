"""Offline DeBERTa pin and shared-policy checks; no neural imports or downloads."""

import hashlib
import runpy
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from deepinvestigator import semantic_deberta, semantic_minilm
from deepinvestigator.semantic import EvidenceExcerpt, VerificationRequest


def test_model_identity_and_shared_policy() -> None:
    assert semantic_deberta.MODEL_ID == "cross-encoder/nli-deberta-v3-base"
    assert len(semantic_deberta.REVISION) == 40
    assert semantic_deberta.LABELS == {0: "contradiction", 1: "entailment", 2: "neutral"}
    calls: list[tuple[str, str]] = []

    def score(premise: str, hypothesis: str) -> tuple[float, ...]:
        calls.append((premise, hypothesis))
        return (0, 5, 0) if premise != "conflict" else (5, 0, 0)

    request = VerificationRequest(
        claim="The pump runs.",
        evidence=tuple(
            EvidenceExcerpt(evidence_id=f"e{i}", content=text)
            for i, text in enumerate(("support", "conflict", "support again"))
        ),
    )
    result = semantic_deberta.DeBERTaVerifier(score).verify(request)
    assert calls == [(text, request.claim) for text in ("support", "conflict", "support again")]
    assert result.verifier_id == "deberta-nli-fp32-v1"
    assert result.verdict == "insufficient_evidence"
    assert not result.relevant_evidence_ids


def test_threshold_abstention_attribution_and_operational_failure() -> None:
    request = VerificationRequest(
        claim="The pump runs.",
        evidence=tuple(
            EvidenceExcerpt(evidence_id=f"e{i}", content=text)
            for i, text in enumerate(("first", "neutral", "last"))
        ),
    )
    logits = iter(((0, 5, 0), (0, 0, 5), (0, 5, 0)))
    result = semantic_deberta.DeBERTaVerifier(lambda *_: next(logits)).verify(request)
    assert result.verdict == "supported"
    assert result.relevant_evidence_ids == ("e0", "e2")
    assert semantic_deberta.DeBERTaVerifier(lambda *_: (0, 1, 0)).verify(request).verdict == (
        "insufficient_evidence"
    )

    def timeout(*_args: str) -> None:
        raise TimeoutError("private detail")

    unavailable = semantic_deberta.DeBERTaVerifier(timeout).verify(request)
    assert unavailable.status == "unavailable"
    assert unavailable.verdict is None
    assert "private detail" not in str(unavailable.diagnostic)


def test_pinned_artifact_integrity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = b"pinned config"
    weights = b"pinned weights"
    (tmp_path / "config.json").write_bytes(config)
    (tmp_path / "model.safetensors").write_bytes(weights)
    blob = hashlib.sha1(f"blob {len(config)}\0".encode() + config, usedforsecurity=False)
    monkeypatch.setattr(semantic_deberta, "METADATA_BLOBS", {"config.json": blob.hexdigest()})
    monkeypatch.setattr(semantic_deberta, "WEIGHT_SHA256", hashlib.sha256(weights).hexdigest())
    assert semantic_deberta._fingerprint_snapshot(tmp_path) == {
        "config.json": hashlib.sha256(config).hexdigest(),
        "model.safetensors": hashlib.sha256(weights).hexdigest(),
    }
    (tmp_path / "model.safetensors").write_bytes(b"corrupt")
    with pytest.raises(semantic_deberta.DeBERTaLoadError, match="SHA-256 mismatch"):
        semantic_deberta._fingerprint_snapshot(tmp_path)


@pytest.mark.parametrize("broken", ["tokenizer", "labels", "limit", "architecture", "count"])
def test_loader_rejects_incompatible_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: str
) -> None:
    tokenizer = SimpleNamespace(is_fast=broken != "tokenizer", model_max_length=512)
    model = SimpleNamespace(
        config=SimpleNamespace(
            id2label=semantic_deberta.LABELS if broken != "labels" else {0: "wrong"},
            architectures=[semantic_deberta.ARCHITECTURE] if broken != "architecture" else [],
        ),
        num_parameters=lambda: semantic_deberta.PARAMETERS if broken != "count" else 0,
    )
    if broken == "limit":
        tokenizer.model_max_length = 1024
    torch = SimpleNamespace(
        backends=SimpleNamespace(cuda=SimpleNamespace(is_built=lambda: False)),
        version=SimpleNamespace(hip=None),
        float32="fp32",
        set_num_threads=lambda _: None,
        set_num_interop_threads=lambda _: None,
        inference_mode=nullcontext,
    )
    transformers = SimpleNamespace(
        AutoTokenizer=SimpleNamespace(from_pretrained=lambda *_args, **_kwargs: tokenizer),
        AutoModelForSequenceClassification=SimpleNamespace(
            from_pretrained=lambda *_args, **_kwargs: model
        ),
    )
    monkeypatch.setattr(semantic_deberta, "_fingerprint_snapshot", lambda _: {})
    monkeypatch.setattr(
        semantic_minilm.importlib,
        "import_module",
        {"torch": torch, "transformers": transformers}.__getitem__,
    )
    with pytest.raises(semantic_deberta.DeBERTaLoadError) as error:
        semantic_deberta.load_deberta(tmp_path, threads=4)
    assert error.value.status == "error"


def test_missing_snapshot_and_fixed_threads(tmp_path: Path) -> None:
    with pytest.raises(semantic_deberta.DeBERTaLoadError) as error:
        semantic_deberta.load_deberta(tmp_path, threads=4)
    assert error.value.status == "unavailable"
    with pytest.raises(semantic_deberta.DeBERTaLoadError, match="four threads"):
        semantic_deberta.load_deberta(tmp_path, threads=2)


def test_rules_cli_does_not_import_optional_deberta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = Path("scripts/run_semantic_development_evaluation.py")
    monkeypatch.setitem(sys.modules, "deepinvestigator.semantic_deberta", None)
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setitem(sys.modules, "transformers", None)
    monkeypatch.setattr(sys, "argv", [str(cli), "--output-dir", str(tmp_path / "rules")])
    monkeypatch.setattr("deepinvestigator.evaluation.semantic_runner.write_report", lambda *_: None)
    runpy.run_path(str(cli), run_name="__main__")
