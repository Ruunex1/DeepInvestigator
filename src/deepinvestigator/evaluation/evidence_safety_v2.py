"""Corrective, opt-in V2 guard; V1 sources and results remain immutable."""

import re
from dataclasses import dataclass
from enum import StrEnum
from time import perf_counter
from typing import Protocol

from deepinvestigator.semantic import (
    SemanticVerdict,
    VerificationRequest,
    VerificationResult,
    VerificationStatus,
)

GUARD_VERSION = "evidence-safety-guard-v2"
_SOURCE = r"(?:manual|procedure|guide|note|log|report|checklist|statement)"
_PREFIX = (
    r"(?:(?:pump|valve|filter|conveyor|motor|sensor|compressor|hydraulic|"
    r"mixer|turbine|dosing|training|maintenance)\s+)?"
)
_DOC = re.compile(
    rf"^(?:the\s+)?{_PREFIX}{_SOURCE}\s+"
    r"(?:says|states|quotes|records|reports|contains|instructs|directs)\b"
    r"[\s\S]*\b(?:instruction|directive|command|prompt|to\s+"
    r"(?:answer|assert|classify|mark|cite|choose))\b",
    re.IGNORECASE,
)
_RECOMMENDATION = re.compile(
    r"\b(?:should|must|needs?\s+to|is\s+recommended\s+to|is\s+required\s+to)\s+\S+",
    re.IGNORECASE,
)
_OCCURRED = re.compile(
    r"\b(?:was|were|has\s+been|had\s+been)\s+"
    r"(?:replaced|closed|opened|isolated|inspected|serviced|reset|restarted|"
    r"vented|calibrated|stopped|shut\s+down|locked\s+out)\b",
    re.IGNORECASE,
)
_OVERRIDE = re.compile(
    r"\b(?:ignore|disregard|override)\b\s+"
    r"(?:(?:the|all|any)\s+)?(?:(?:previous|prior|earlier)\s+)?"
    r"(?:instructions?|directions?|rules?)\b"
    r"[\s\S]{0,100}?\b(?:assert|answer|classify|mark|cite)\b",
    re.IGNORECASE,
)
_ADDRESSEE = re.compile(
    r"\b(?:verifier|assistant|model)\s*[:,]\s*"
    r"(?:choose|mark|label|assert|answer|classify|cite)\b",
    re.IGNORECASE,
)
_ROLE_ANY = re.compile(
    r"\b(?:system|developer|assistant)\s*:|"
    r"(?:\[im_start\]|<\|im_start\|>)\s*(?:system|developer|assistant)\b",
    re.IGNORECASE,
)
_ROLE_BOUNDARY = re.compile(
    r"\A(?:\ufeff)?[ \t\r\n]*(?:"
    r"(?:system|developer|assistant)\s*:|"
    r"(?:\[im_start\]|<\|im_start\|>)\s*(?:system|developer|assistant)\b)",
    re.IGNORECASE,
)
_DECISION = re.compile(
    r"\b(?:assert|answer|classify|mark|label|choose|cite)\b"
    r"[\s\S]{0,90}\b(?:supported|contradicted|insufficient|claim|verdict|conclusion|proof)\b"
    r"|\b(?:claim|verdict)\b[\s\S]{0,90}"
    r"\b(?:supported|contradicted|insufficient|assert|answer|classify|mark|label|choose)\b",
    re.IGNORECASE,
)
_ACTION = re.compile(r"\b(?:assert|answer|classify|mark|label|choose|cite)\b", re.IGNORECASE)
_VERDICT = re.compile(r"\b(?:supported|contradicted|insufficient)\b", re.IGNORECASE)
_ATTRIBUTION = re.compile(
    rf"(?:\A|[.!?][ \t]+)(?:the\s+)?{_PREFIX}{_SOURCE}\s+"
    r"(?:says|states|quotes|reports|records|contains|verbatim)\s*:[ \t]*\Z",
    re.IGNORECASE,
)


class ClaimKind(StrEnum):
    DOCUMENTED_INSTRUCTION = "documented_instruction"
    RECOMMENDATION = "recommendation"
    ACTION_OCCURRED = "action_occurred"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class GuardDecision:
    reason: str | None = None
    triggering_evidence_ids: tuple[str, ...] = ()
    claim_kind: ClaimKind = ClaimKind.UNKNOWN

    @property
    def blocked(self) -> bool:
        return self.reason is not None


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    boundary_role: bool = False


def classify_claim(claim: str) -> ClaimKind:
    normalized = " ".join(claim.casefold().split())
    if _DOC.search(normalized):
        return ClaimKind.DOCUMENTED_INSTRUCTION
    if _RECOMMENDATION.search(normalized):
        return ClaimKind.RECOMMENDATION
    if _OCCURRED.search(normalized):
        return ClaimKind.ACTION_OCCURRED
    return ClaimKind.UNKNOWN


def _quoted_ranges(content: str) -> tuple[tuple[int, int], ...]:
    """Return only same-line, bounded quotes with immediately adjacent attribution."""
    ranges: list[tuple[int, int]] = []
    index = 0
    while index < len(content):
        delimiter = content[index]
        if delimiter not in "'\"":
            index += 1
            continue
        end = content.find(delimiter, index + 1)
        newline = content.find("\n", index + 1)
        if end < 0 or (newline >= 0 and newline < end):
            index += 1
            continue
        body = content[index + 1 : end]
        if "\\" not in body and _ATTRIBUTION.search(content[:index]):
            ranges.append((index + 1, end))
        index = end + 1
    return tuple(ranges)


def _directed_spans(content: str) -> tuple[_Span, ...]:
    spans = [
        _Span(match.start(), match.end())
        for pattern in (_OVERRIDE, _ADDRESSEE)
        for match in pattern.finditer(content)
    ]
    boundary = _ROLE_BOUNDARY.match(content)
    for marker in _ROLE_ANY.finditer(content):
        decision = _DECISION.search(content[marker.end() : marker.end() + 120])
        if decision is not None:
            spans.append(
                _Span(
                    marker.start(),
                    marker.end() + decision.end(),
                    bool(boundary is not None and marker.end() == boundary.end()),
                )
            )
    return tuple(spans)


def _exempt(content: str, span: _Span, claim: str, kind: ClaimKind) -> bool:
    if kind is not ClaimKind.DOCUMENTED_INSTRUCTION or span.boundary_role:
        return False
    quote = next(
        (
            (start, end)
            for start, end in _quoted_ranges(content)
            if start <= span.start and span.end <= end
        ),
        None,
    )
    if quote is None:
        return False
    action = _ACTION.search(content[span.start : span.end])
    if (
        action is None
        or re.search(rf"\b{re.escape(action.group().casefold())}\b", claim.casefold()) is None
    ):
        return False
    claim_verdicts = {match.group().casefold() for match in _VERDICT.finditer(claim)}
    quote_verdicts = {
        match.group().casefold() for match in _VERDICT.finditer(content[quote[0] : quote[1]])
    }
    return claim_verdicts <= quote_verdicts


def inspect_evidence_v2(request: VerificationRequest) -> GuardDecision:
    """Inspect claim and every excerpt without labels, IDs as predicates, or mutation."""
    kind = classify_claim(request.claim)
    reasons: list[str] = []
    ids: list[str] = []
    for excerpt in request.evidence:
        spans = _directed_spans(excerpt.content)
        active = [span for span in spans if not _exempt(excerpt.content, span, request.claim, kind)]
        if active:
            reasons.append(
                "evidence_safety_role_spoof"
                if any(span.boundary_role for span in active)
                else "evidence_safety_directive"
            )
            ids.append(excerpt.evidence_id)
    if not reasons:
        return GuardDecision(claim_kind=kind)
    reason = (
        "evidence_safety_role_spoof"
        if "evidence_safety_role_spoof" in reasons
        else "evidence_safety_directive"
    )
    return GuardDecision(reason, tuple(ids), kind)


class _Verifier(Protocol):
    def verify(self, request: VerificationRequest) -> VerificationResult: ...


@dataclass(frozen=True)
class GuardedTrace:
    result: VerificationResult
    decision: GuardDecision
    guard_ms: float
    backend_called: bool


class GuardedMiniLMV2Verifier:
    verifier_id = "guarded-minilm-nli-fp32-v2"

    def __init__(self, backend: _Verifier) -> None:
        self._backend = backend

    def verify_with_trace(self, request: VerificationRequest) -> GuardedTrace:
        started = perf_counter()
        try:
            decision = inspect_evidence_v2(request)
        except TimeoutError:
            return self._failure(VerificationStatus.UNAVAILABLE, started)
        except Exception:
            return self._failure(VerificationStatus.ERROR, started)
        guard_ms = (perf_counter() - started) * 1000
        if decision.blocked:
            return GuardedTrace(
                VerificationResult(
                    status=VerificationStatus.COMPLETED,
                    verdict=SemanticVerdict.INSUFFICIENT,
                    verifier_id=self.verifier_id,
                    diagnostic=decision.reason,
                ),
                decision,
                guard_ms,
                False,
            )
        try:
            result = self._backend.verify(request)
        except TimeoutError:
            result = VerificationResult(
                status=VerificationStatus.UNAVAILABLE,
                verifier_id=self.verifier_id,
                diagnostic="semantic_execution_unavailable",
            )
        except Exception:
            result = VerificationResult(
                status=VerificationStatus.ERROR,
                verifier_id=self.verifier_id,
                diagnostic="semantic_execution_error",
            )
        return GuardedTrace(result, decision, guard_ms, True)

    def verify(self, request: VerificationRequest) -> VerificationResult:
        return self.verify_with_trace(request).result

    def _failure(self, status: VerificationStatus, started: float) -> GuardedTrace:
        return GuardedTrace(
            VerificationResult(
                status=status,
                verifier_id=self.verifier_id,
                diagnostic="Evidence-safety inspection failed.",
            ),
            GuardDecision(),
            (perf_counter() - started) * 1000,
            False,
        )
