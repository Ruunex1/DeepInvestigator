"""Exercise the NLI policy and adapter without the optional runtime or weights."""

import math
import runpy
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from deepinvestigator import semantic_minilm
from deepinvestigator.semantic import EvidenceExcerpt, VerificationRequest
from deepinvestigator.semantic_minilm import MiniLMLoadError, MiniLMVerifier, load_minilm


def request(*texts: str) -> VerificationRequest:
    return VerificationRequest(
        claim="The pump is running.",
        evidence=tuple(
            EvidenceExcerpt(evidence_id=f"e{index}", content=content)
            for index, content in enumerate(texts)
        ),
    )


def test_pair_order_and_attribution() -> None:
    calls = []

    def scorer(premise: str, hypothesis: str) -> tuple[float, ...]:
        calls.append((premise, hypothesis))
        return (0, 5, 0) if premise != "unrelated" else (0, 0, 5)

    result = MiniLMVerifier(scorer).verify(request("first", "unrelated", "last"))
    assert calls == [(text, "The pump is running.") for text in ("first", "unrelated", "last")]
    assert result.verdict == "supported"
    assert result.relevant_evidence_ids == ("e0", "e2")


@pytest.mark.parametrize(
    ("logits", "verdict"),
    [
        ((5, 0, 0), "contradicted"),
        ((0, 0, 5), "insufficient_evidence"),
        ((5, 5, 0), "insufficient_evidence"),
        ((0, math.log(8), 0), "supported"),
        ((0, math.log(7.99), 0), "insufficient_evidence"),
    ],
)
def test_labels_and_score_floor(logits: tuple[float, ...], verdict: str) -> None:
    assert MiniLMVerifier(lambda *_: logits).verify(request("text")).verdict == verdict


def test_margin_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    # At the production 0.80 floor, the gap to second place is at least 0.60.
    # Lower only the score floor to independently exercise the margin check.
    monkeypatch.setattr(semantic_minilm, "MIN_SCORE", 0.40)
    assert semantic_minilm._qualifying_label((0, math.log(1.751), 0)) == 1
    assert semantic_minilm._qualifying_label((0, math.log(1.749), 0)) is None


def test_conflict_and_overlimit_veto_support() -> None:
    logits = iter([(0, 5, 0), (5, 0, 0)])
    result = MiniLMVerifier(lambda *_: next(logits)).verify(request("support", "conflict"))
    assert result.verdict == "insufficient_evidence"
    assert result.diagnostic == "Qualifying evidence conflicts."
    assert not result.relevant_evidence_ids
    logits_with_overflow = iter([(0, 5, 0), None])
    result = MiniLMVerifier(lambda *_: next(logits_with_overflow)).verify(request("short", "long"))
    assert result.verdict == "insufficient_evidence"
    assert result.diagnostic is not None and "512" in result.diagnostic
    assert not result.relevant_evidence_ids


def test_empty_evidence_never_calls_model() -> None:
    def scorer(*_args: str) -> None:
        pytest.fail("No pair should be scored")

    assert MiniLMVerifier(scorer).verify(request()).verdict == "insufficient_evidence"


@pytest.mark.parametrize("logits", [(1, 2), (float("nan"), 2, 3), (0, 1, float("inf"))])
def test_invalid_logits_discard_prior_support(logits: tuple[float, ...]) -> None:
    scores = iter([(0, 5, 0), logits])
    result = MiniLMVerifier(lambda *_: next(scores)).verify(request("support", "bad"))
    assert result.status == "error"
    assert result.verdict is None and not result.relevant_evidence_ids


@pytest.mark.parametrize(
    ("exception", "status"), [(RuntimeError, "error"), (TimeoutError, "unavailable")]
)
def test_operational_failure(exception: type[Exception], status: str) -> None:
    def scorer(*_args: str) -> None:
        raise exception("private information")

    result = MiniLMVerifier(scorer).verify(request("text"))
    assert result.status == status
    assert result.verdict is None and not result.relevant_evidence_ids
    assert "private information" not in str(result.diagnostic)


def test_missing_snapshot(tmp_path: Path) -> None:
    with pytest.raises(MiniLMLoadError) as error:
        load_minilm(tmp_path, threads=1)
    assert error.value.status == "unavailable"


def test_missing_dependency(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(semantic_minilm, "_fingerprint_snapshot", lambda _: {})

    def missing(_name: str) -> None:
        raise ModuleNotFoundError("torch")

    monkeypatch.setattr(semantic_minilm.importlib, "import_module", missing)
    with pytest.raises(MiniLMLoadError) as error:
        load_minilm(tmp_path, threads=1)
    assert error.value.status == "unavailable"


def test_local_runtime_reuses_model_and_checks_512_token_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loads = []
    predictions = []

    class Tokenizer:
        model_max_length = 512

        def __call__(self, premise, hypothesis, **options):
            assert hypothesis == "The pump is running."
            assert options == {"truncation": False, "verbose": False, "return_tensors": "pt"}
            return {"input_ids": SimpleNamespace(shape=(1, int(premise)))}

    class Model:
        config = SimpleNamespace(id2label={0: "contradiction", 1: "entailment", 2: "neutral"})

        def to(self, **options):
            assert options == {"device": "cpu", "dtype": "fp32"}
            return self

        def eval(self):
            return self

        def __call__(self, **inputs):
            predictions.append(inputs)

            class Logits(list):
                shape = (1, 3)

            return SimpleNamespace(logits=Logits([SimpleNamespace(tolist=lambda: [0, 5, 0])]))

    def loader(instance, **expected):
        def load(path, **options):
            assert path == tmp_path
            assert options == {"local_files_only": True, "trust_remote_code": False, **expected}
            loads.append(instance)
            return instance

        return SimpleNamespace(from_pretrained=load)

    fake_torch = SimpleNamespace(
        backends=SimpleNamespace(cuda=SimpleNamespace(is_built=lambda: False)),
        version=SimpleNamespace(hip=None),
        float32="fp32",
        set_num_threads=lambda _: None,
        set_num_interop_threads=lambda _: None,
        get_num_threads=lambda: 2,
        get_num_interop_threads=lambda: 1,
        inference_mode=nullcontext,
    )
    fake_transformers = SimpleNamespace(
        AutoTokenizer=loader(Tokenizer(), use_fast=True),
        AutoModelForSequenceClassification=loader(Model(), use_safetensors=True, dtype="fp32"),
    )
    modules = {"torch": fake_torch, "transformers": fake_transformers}
    monkeypatch.setattr(semantic_minilm, "_fingerprint_snapshot", lambda _: {})
    monkeypatch.setattr(semantic_minilm, "version", lambda _: "fake")
    monkeypatch.setattr(semantic_minilm.importlib, "import_module", modules.__getitem__)
    verifier, metadata = load_minilm(tmp_path, threads=2)
    assert verifier.verify(request("512")).verdict == "supported"
    assert verifier.verify(request("513")).verdict == "insufficient_evidence"
    assert verifier.verify(request("512")).verdict == "supported"
    assert len(loads) == len(predictions) == 2
    assert metadata["intra_op_threads"] == 2


def test_default_cli_does_not_import_neural_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = Path("scripts/run_semantic_development_evaluation.py")
    output = tmp_path / "data" / "processed" / "rules"
    monkeypatch.setitem(sys.modules, "deepinvestigator.semantic_minilm", None)
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setitem(sys.modules, "transformers", None)
    monkeypatch.setattr(sys, "argv", [str(cli), "--output-dir", str(output)])
    monkeypatch.setattr("deepinvestigator.evaluation.semantic_runner.write_report", lambda *_: None)
    runpy.run_path(str(cli), run_name="__main__")
