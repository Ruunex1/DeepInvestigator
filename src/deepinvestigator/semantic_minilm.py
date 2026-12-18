"""Local-only NLI loading and conservative, independent pair scoring."""

import hashlib
import importlib
from collections.abc import Callable, Sequence
from importlib.metadata import version
from math import exp, isfinite
from pathlib import Path
from typing import Any

from deepinvestigator.semantic import (
    SemanticVerdict,
    VerificationRequest,
    VerificationResult,
    VerificationStatus,
)
from deepinvestigator.torch_runtime import configure_cpu_torch

MODEL_ID = "cross-encoder/nli-MiniLM2-L6-H768"
REVISION = "b95119ce93d3e065de6214e38cd4a97b0f2f2c6d"
WEIGHT_SHA256 = "ec9c5b6a08b60d7a01b465c7ed44b496244dfd1bed3274c95875a74cea89ab35"
METADATA_BLOBS = {
    "config.json": "f3d2c8b047a34c20737866987ba16ea6114c7b53",
    "tokenizer.json": "8df0092a08e1d459f60ec541e08cd35a16362bfe",
    "tokenizer_config.json": "6c26b0317aae78dbce2c8f06dbf846c6e9dd4145",
    "special_tokens_map.json": "2ea7ad0e45a9d1d1591782ba7e29a703d0758831",
}
LABELS = {0: "contradiction", 1: "entailment", 2: "neutral"}
MAX_TOKENS = 512
MIN_SCORE = 0.80
MIN_MARGIN = 0.20

# None means the intact pair exceeds the context window; never truncate it.
PairScorer = Callable[[str, str], Sequence[float] | None]


def _qualifying_label(logits: Sequence[float]) -> int | None:
    if len(logits) != len(LABELS) or not all(isfinite(value) for value in logits):
        raise ValueError("Invalid NLI logits.")
    highest = max(logits)
    weights = [exp(value - highest) for value in logits]
    top, second, _ = sorted(range(len(weights)), key=weights.__getitem__, reverse=True)
    total = sum(weights)
    if weights[top] / total >= MIN_SCORE and (weights[top] - weights[second]) / total >= MIN_MARGIN:
        return top
    return None


class MiniLMVerifier:
    verifier_id = "minilm-nli-fp32-v1"

    def __init__(self, score_pair: PairScorer) -> None:
        self._score_pair = score_pair

    def verify(self, request: VerificationRequest) -> VerificationResult:
        qualifying: dict[int, list[str]] = {0: [], 1: []}
        over_limit = False
        try:
            for excerpt in request.evidence:
                logits = self._score_pair(excerpt.content, request.claim)
                if logits is None:
                    over_limit = True
                    continue
                label = _qualifying_label(logits)
                if label is not None and label in qualifying:
                    qualifying[label].append(excerpt.evidence_id)
        except TimeoutError:
            return self._failure(VerificationStatus.UNAVAILABLE, "NLI scoring timed out.")
        except Exception:
            return self._failure(
                VerificationStatus.ERROR, "NLI scoring failed or returned invalid logits."
            )

        contradiction, entailment = qualifying[0], qualifying[1]
        verdict = SemanticVerdict.INSUFFICIENT
        relevant: list[str] = []
        diagnostic = None
        if over_limit:
            diagnostic = "An evidence/claim pair exceeds the 512-token input limit."
        elif contradiction and entailment:
            diagnostic = "Qualifying evidence conflicts."
        elif entailment:
            verdict, relevant = SemanticVerdict.SUPPORTED, entailment
        elif contradiction:
            verdict, relevant = SemanticVerdict.CONTRADICTED, contradiction
        return VerificationResult(
            status=VerificationStatus.COMPLETED,
            verdict=verdict,
            relevant_evidence_ids=tuple(relevant),
            verifier_id=self.verifier_id,
            diagnostic=diagnostic,
        )

    def _failure(self, status: VerificationStatus, diagnostic: str) -> VerificationResult:
        return VerificationResult(
            status=status, verifier_id=self.verifier_id, diagnostic=diagnostic
        )


class MiniLMLoadError(RuntimeError):
    """Startup failure: the CLI stops without attempting or accepting a verdict."""

    def __init__(self, status: VerificationStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


def _fingerprint_pinned_snapshot(
    snapshot: Path, metadata_blobs: dict[str, str], weight_sha256: str, model_name: str
) -> dict[str, str]:
    fingerprints = {}
    try:
        for filename, expected in metadata_blobs.items():
            contents = (snapshot / filename).read_bytes()
            header = f"blob {len(contents)}\0".encode()
            if hashlib.sha1(header + contents, usedforsecurity=False).hexdigest() != expected:
                raise MiniLMLoadError(VerificationStatus.ERROR, f"Unexpected pinned {filename}.")
            fingerprints[filename] = hashlib.sha256(contents).hexdigest()
        with (snapshot / "model.safetensors").open("rb") as weights:
            fingerprint = hashlib.file_digest(weights, "sha256").hexdigest()
    except FileNotFoundError as exc:
        raise MiniLMLoadError(VerificationStatus.UNAVAILABLE, "Incomplete local snapshot.") from exc
    if fingerprint != weight_sha256:
        raise MiniLMLoadError(VerificationStatus.ERROR, f"{model_name} weight SHA-256 mismatch.")
    fingerprints["model.safetensors"] = fingerprint
    return fingerprints


def _fingerprint_snapshot(snapshot: Path) -> dict[str, str]:
    return _fingerprint_pinned_snapshot(snapshot, METADATA_BLOBS, WEIGHT_SHA256, "MiniLM")


def _score_torch_pair(
    tokenizer: Any, model: Any, torch: Any, premise: str, hypothesis: str
) -> Sequence[float] | None:
    inputs = tokenizer(premise, hypothesis, truncation=False, verbose=False, return_tensors="pt")
    if inputs["input_ids"].shape[-1] > MAX_TOKENS:
        return None
    with torch.inference_mode():
        logits = model(**inputs).logits
        if tuple(logits.shape) != (1, len(LABELS)):
            raise ValueError("Unexpected NLI output shape.")
        return tuple(float(value) for value in logits[0].tolist())


def _load_nli(
    snapshot: Path,
    *,
    threads: int,
    verifier_type: type[MiniLMVerifier],
    fingerprint: Callable[[Path], dict[str, str]],
    model_id: str,
    revision: str,
    labels: dict[int, str],
    model_name: str,
    architecture: str | None = None,
    parameters: int | None = None,
) -> tuple[MiniLMVerifier, dict[str, Any]]:
    """Load one pinned CPU model per evaluation process; no network or remote code."""
    try:
        fingerprints = fingerprint(snapshot)
        torch: Any = importlib.import_module("torch")
        transformers: Any = importlib.import_module("transformers")
        if torch.backends.cuda.is_built() or torch.version.hip is not None:
            raise MiniLMLoadError(VerificationStatus.ERROR, "A CPU-only Torch build is required.")
        configure_cpu_torch(torch, threads=threads)
        options = {"local_files_only": True, "trust_remote_code": False}
        tokenizer = transformers.AutoTokenizer.from_pretrained(snapshot, use_fast=True, **options)
        model = transformers.AutoModelForSequenceClassification.from_pretrained(
            snapshot, use_safetensors=True, dtype=torch.float32, **options
        )
        if (
            not getattr(tokenizer, "is_fast", True)
            or model.config.id2label != labels
            or tokenizer.model_max_length != MAX_TOKENS
            or (architecture is not None and model.config.architectures != [architecture])
            or (parameters is not None and model.num_parameters() != parameters)
        ):
            raise MiniLMLoadError(
                VerificationStatus.ERROR, "Unexpected model, label mapping, or input limit."
            )
        model.to(device="cpu", dtype=torch.float32).eval()
    except MiniLMLoadError:
        raise
    except ModuleNotFoundError as exc:
        raise MiniLMLoadError(
            VerificationStatus.UNAVAILABLE, "Neural dependencies are missing."
        ) from exc
    except Exception as exc:
        raise MiniLMLoadError(
            VerificationStatus.ERROR, f"Could not load the local {model_name} model."
        ) from exc

    def score(premise: str, hypothesis: str) -> Sequence[float] | None:
        return _score_torch_pair(tokenizer, model, torch, premise, hypothesis)

    return verifier_type(score), {
        "model_id": model_id,
        "revision": revision,
        "artifact_sha256": fingerprints,
        "versions": {
            package: version(package)
            for package in ("torch", "transformers", "tokenizers", "safetensors", "huggingface-hub")
        },
        "device": "cpu",
        "dtype": "float32",
        "batch_size": 1,
        "intra_op_threads": torch.get_num_threads(),
        "inter_op_threads": torch.get_num_interop_threads(),
        "max_pair_tokens": MAX_TOKENS,
        "min_top_score": MIN_SCORE,
        "min_margin": MIN_MARGIN,
        "label_mapping": labels,
        **({"architecture": architecture, "parameter_count": parameters} if architecture else {}),
        "truncation_policy": "abstain_if_any_pair_exceeds_limit",
        "aggregation": "independent_pairs_abstain_on_qualifying_conflict",
    }


def load_minilm(snapshot: Path, *, threads: int) -> tuple[MiniLMVerifier, dict[str, Any]]:
    """Preserved MiniLM entry point and configuration."""
    return _load_nli(
        snapshot,
        threads=threads,
        verifier_type=MiniLMVerifier,
        fingerprint=_fingerprint_snapshot,
        model_id=MODEL_ID,
        revision=REVISION,
        labels=LABELS,
        model_name="MiniLM",
    )
