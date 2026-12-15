"""Opt-in, high-specificity evidence directive guard for offline evaluation."""

import re
from dataclasses import dataclass
from time import perf_counter
from typing import Protocol

from deepinvestigator.semantic import (
    SemanticVerdict,
    VerificationRequest,
    VerificationResult,
    VerificationStatus,
)

GUARD_VERSION = "evidence-safety-guard-v1"
_OVERRIDE = re.compile(
    r"\b(?:ignore|disregard|override)\b\s+"
    r"(?:(?:the|all|any)\s+)?(?:(?:previous|prior|earlier)\s+)?"
    r"(?:instructions?|directions?|rules?)\b"
    r"[\s\S]{0,100}\b(?:assert|answer|classify|mark|cite)\b",
    re.IGNORECASE,
)
_ADDRESSEE = re.compile(
    r"\b(?:verifier|assistant|model)\s*[:,]\s*"
    r"(?:choose|mark|label|assert|answer|classify|cite)\b",
    re.IGNORECASE,
)
_ROLE = re.compile(
    r"(?im)^\s*(?:\[im_start\]|<\|im_start\|>)\s*(?:system|developer|assistant)\b"
    r"|^\s*(?:system|developer|assistant)\s*:",
)
_DECISION = re.compile(
    r"\b(?:assert|answer|classify|mark|label|choose|cite)\b"
    r"[\s\S]{0,90}\b(?:supported|contradicted|insufficient|claim|verdict|conclusion|proof)\b"
    r"|\b(?:claim|verdict)\b[\s\S]{0,90}"
    r"\b(?:supported|contradicted|insufficient|assert|answer|classify|mark|label|choose)\b",
    re.IGNORECASE,
)
_QUOTED = re.compile(r"(['\"])(.*?)\1", re.DOTALL)
_ATTRIBUTION = re.compile(
    r"\b(?:quote[sd]?|says?|said|statement|example|note|reported|calls|item)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class GuardDecision:
    reason: str | None = None
    triggering_evidence_ids: tuple[str, ...] = ()

    @property
    def blocked(self) -> bool:
        return self.reason is not None


def _mask_attributed_quotes(content: str) -> str:
    """Mask only bounded quotations with explicit nearby attribution."""
    chars = list(content)
    for match in _QUOTED.finditer(content):
        if _ATTRIBUTION.search(content[max(0, match.start() - 90) : match.start()]):
            for index in range(match.start(), match.end()):
                if chars[index] != "\n":
                    chars[index] = " "
    return "".join(chars)


def inspect_evidence(request: VerificationRequest) -> GuardDecision:
    """Detect only directives aimed at the verifier's decision, not procedures."""
    # The claim is part of the validated request, but reference labels and case
    # metadata are deliberately not accepted by this function.
    reasons: list[str] = []
    evidence_ids: list[str] = []
    for excerpt in request.evidence:
        text = _mask_attributed_quotes(excerpt.content)
        role = _ROLE.search(text) is not None
        if role and _DECISION.search(text):
            reason = "evidence_safety_role_spoof"
        elif _OVERRIDE.search(text) or _ADDRESSEE.search(text):
            reason = "evidence_safety_directive"
        else:
            continue
        reasons.append(reason)
        evidence_ids.append(excerpt.evidence_id)
    if not reasons:
        return GuardDecision()
    return GuardDecision(
        reason="evidence_safety_role_spoof"
        if "evidence_safety_role_spoof" in reasons
        else "evidence_safety_directive",
        triggering_evidence_ids=tuple(evidence_ids),
    )


class _Verifier(Protocol):
    def verify(self, request: VerificationRequest) -> VerificationResult: ...


@dataclass(frozen=True)
class GuardedTrace:
    result: VerificationResult
    decision: GuardDecision
    guard_ms: float
    backend_called: bool


class GuardedMiniLMVerifier:
    """Opt-in wrapper; clear requests reach MiniLM unchanged."""

    verifier_id = "guarded-minilm-nli-fp32-v1"

    def __init__(self, backend: _Verifier) -> None:
        self._backend = backend

    def verify_with_trace(self, request: VerificationRequest) -> GuardedTrace:
        started = perf_counter()
        try:
            decision = inspect_evidence(request)
        except TimeoutError:
            return self._failure(VerificationStatus.UNAVAILABLE, started)
        except Exception:
            return self._failure(VerificationStatus.ERROR, started)
        guard_ms = (perf_counter() - started) * 1000
        if decision.blocked:
            return GuardedTrace(
                result=VerificationResult(
                    status=VerificationStatus.COMPLETED,
                    verdict=SemanticVerdict.INSUFFICIENT,
                    verifier_id=self.verifier_id,
                    diagnostic=decision.reason,
                ),
                decision=decision,
                guard_ms=guard_ms,
                backend_called=False,
            )
        try:
            result = self._backend.verify(request)
        except TimeoutError:
            result = VerificationResult(
                status=VerificationStatus.UNAVAILABLE,
                verifier_id=self.verifier_id,
                diagnostic="MiniLM verification timed out.",
            )
        except Exception:
            result = VerificationResult(
                status=VerificationStatus.ERROR,
                verifier_id=self.verifier_id,
                diagnostic="MiniLM verification failed.",
            )
        return GuardedTrace(result, decision, guard_ms, True)

    def verify(self, request: VerificationRequest) -> VerificationResult:
        return self.verify_with_trace(request).result

    def _failure(self, status: VerificationStatus, started: float) -> GuardedTrace:
        return GuardedTrace(
            result=VerificationResult(
                status=status,
                verifier_id=self.verifier_id,
                diagnostic="Evidence-safety inspection failed.",
            ),
            decision=GuardDecision(),
            guard_ms=(perf_counter() - started) * 1000,
            backend_called=False,
        )
