"""Provider-independent semantic-verification contracts, not mission integration."""

from collections import deque
from enum import StrEnum
from typing import Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SemanticVerdict(StrEnum):
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    INSUFFICIENT = "insufficient_evidence"


class VerificationStatus(StrEnum):
    COMPLETED = "completed"
    ERROR = "error"
    UNAVAILABLE = "unavailable"


class EvidenceExcerpt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    evidence_id: str = Field(min_length=1, max_length=128, pattern=r"\S")
    content: str = Field(min_length=1, max_length=20_000, pattern=r"\S")


class VerificationRequest(BaseModel):
    """Only a claim and cited, untrusted passages cross the verifier boundary."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    claim: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    evidence: tuple[EvidenceExcerpt, ...] = Field(max_length=20)

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        ids = [item.evidence_id for item in self.evidence]
        if len(set(ids)) != len(ids):
            raise ValueError("Evidence IDs must be unique")
        return self


class VerificationResult(BaseModel):
    """Operational failure is never represented as a semantic judgment."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    status: VerificationStatus
    verdict: SemanticVerdict | None = None
    relevant_evidence_ids: tuple[str, ...] = Field(default=(), max_length=20)
    verifier_id: str = Field(min_length=1, max_length=128, pattern=r"\S")
    diagnostic: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def consistent_status(self) -> Self:
        if (self.status is VerificationStatus.COMPLETED) != (self.verdict is not None):
            raise ValueError("Only completed verification has a semantic verdict")
        if self.status is not VerificationStatus.COMPLETED and self.relevant_evidence_ids:
            raise ValueError("Operational failure cannot assert relevant evidence")
        if len(set(self.relevant_evidence_ids)) != len(self.relevant_evidence_ids):
            raise ValueError("Relevant evidence IDs must be unique")
        if (
            self.verdict in {SemanticVerdict.SUPPORTED, SemanticVerdict.CONTRADICTED}
            and not self.relevant_evidence_ids
        ):
            raise ValueError("Support or contradiction requires relevant evidence")
        return self


class SemanticVerifier(Protocol):
    """Implementations inspect cited passages jointly and return a typed outcome."""

    def verify(self, request: VerificationRequest) -> VerificationResult: ...


def validate_verification(request: VerificationRequest, result: VerificationResult) -> None:
    """Reject IDs not present in the input; this is not semantic validation."""
    if not set(result.relevant_evidence_ids) <= {item.evidence_id for item in request.evidence}:
        raise ValueError("Verifier referenced evidence outside the request")


class ScriptedVerifier:
    """Deterministic test double; responses are scripted, not inferred."""

    def __init__(self, responses: list[VerificationResult]) -> None:
        self._responses = deque(responses)

    def verify(self, request: VerificationRequest) -> VerificationResult:
        if not self._responses:
            raise RuntimeError("Scripted verifier has no remaining response")
        result = self._responses.popleft()
        validate_verification(request, result)
        return result
