"""Application-level semantic verifier selection; neural loading is process-scoped."""

import os
from dataclasses import dataclass
from pathlib import Path

from deepinvestigator.semantic import (
    SemanticVerifier,
    VerificationRequest,
    VerificationResult,
    VerificationStatus,
)
from deepinvestigator.semantic_rules import ConservativeRuleVerifier

_REVISION = "b95119ce93d3e065de6214e38cd4a97b0f2f2c6d"
_DEFAULT_SNAPSHOT = Path("data/processed/model-cache/minilm-nli") / _REVISION


@dataclass(frozen=True)
class SemanticSettings:
    backend: str = "rules"
    snapshot: Path = _DEFAULT_SNAPSHOT
    threads: int = 4

    @classmethod
    def from_environment(cls) -> "SemanticSettings":
        return cls(
            backend=os.getenv("DEEPINVESTIGATOR_SEMANTIC_BACKEND", "rules").lower(),
            snapshot=Path(os.getenv("DEEPINVESTIGATOR_SEMANTIC_SNAPSHOT", str(_DEFAULT_SNAPSHOT))),
            threads=int(os.getenv("DEEPINVESTIGATOR_SEMANTIC_THREADS", "4")),
        )


class _UnavailableVerifier:
    verifier_id = "guarded-minilm-nli-fp32-v2"

    def __init__(self, status: VerificationStatus, diagnostic: str) -> None:
        self._status = status
        self._diagnostic = diagnostic

    def verify(self, request: VerificationRequest) -> VerificationResult:
        return VerificationResult(
            status=self._status, verifier_id=self.verifier_id, diagnostic=self._diagnostic
        )


def create_semantic_verifier(settings: SemanticSettings | None = None) -> SemanticVerifier:
    """Construct once per application; never download or fall back on load failure."""
    resolved = settings or SemanticSettings.from_environment()
    if resolved.backend == "rules":
        return ConservativeRuleVerifier()
    if resolved.backend == "guarded-minilm-v2":
        from deepinvestigator.evaluation.evidence_safety_v2 import GuardedMiniLMV2Verifier
        from deepinvestigator.semantic_minilm import MiniLMLoadError, load_minilm

        try:
            backend, _metadata = load_minilm(resolved.snapshot, threads=resolved.threads)
        except MiniLMLoadError as error:
            code = (
                "semantic_init_torch_interop_conflict"
                if str(error.__cause__) == "torch_interop_configuration_conflict"
                else "semantic_init_unavailable"
                if error.status == VerificationStatus.UNAVAILABLE
                else "semantic_init_error"
            )
            return _UnavailableVerifier(error.status, code)
        return GuardedMiniLMV2Verifier(backend)
    raise ValueError("DEEPINVESTIGATOR_SEMANTIC_BACKEND must be rules or guarded-minilm-v2")
