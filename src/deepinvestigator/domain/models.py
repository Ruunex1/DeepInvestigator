"""Typed investigation contracts shared across application layers."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

from deepinvestigator.domain.claims import StructuredClaim
from deepinvestigator.domain.provenance import EvidenceProvenance
from deepinvestigator.llm.models import ChatMessage, CompletionResponse, ToolCall


class MissionStatus(StrEnum):
    """Lifecycle states available in the synchronous M1 baseline."""

    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RUNNING = "running"
    INTERRUPTED = "interrupted"
    BUDGET_EXHAUSTED = "budget_exhausted"


class InvestigationStage(StrEnum):
    """Explicit bounded workflow stages."""

    VALIDATE = "validate"
    PLAN = "plan"
    SELECT_TOOL = "select_tool"
    EXECUTE_TOOL = "execute_tool"
    ASSESS_EVIDENCE = "assess_evidence"
    FINALIZE = "finalize"
    VALIDATE_CITATIONS = "validate_citations"
    REPORT = "report"
    COMPLETE = "complete"


class MissionBudget(BaseModel):
    """Per-mission limits and measured consumption."""

    max_steps: int = Field(default=10, ge=1, le=100)
    max_tool_calls: int = Field(default=10, ge=0, le=100)
    max_tokens: int = Field(default=1_000, ge=1)
    max_elapsed_seconds: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=1, ge=0, le=5)
    steps_used: int = 0
    tool_calls_used: int = 0
    tokens_used: int = 0
    provider_retry_attempts: int = 0
    provider_inference_latency_ms: int = 0
    provider_request_latency_ms: int = 0
    application_elapsed_ms: int = 0


class ToolResultStatus(StrEnum):
    """Outcome of a single controlled tool invocation."""

    SUCCESS = "success"
    FAILURE = "failure"


class Evidence(BaseModel):
    """A traceable piece of supporting information."""

    id: str
    source: str
    content: str
    document_id: str | None = None
    page_number: int | None = None
    filename: str | None = None
    source_reference: str | None = None
    retrieval_score: float | None = Field(default=None, allow_inf_nan=False)

    provenance: EvidenceProvenance | None = None

    @model_serializer(mode="wrap")
    def serialize(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        payload: dict[str, Any] = handler(self)
        if self.provenance is None:
            payload.pop("provenance", None)
        return payload


class Finding(BaseModel):
    """A conclusion explicitly categorized by its strength."""

    statement: str
    kind: str
    evidence_ids: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0, le=1)

    claim: StructuredClaim | None = None

    @model_serializer(mode="wrap")
    def serialize(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        payload: dict[str, Any] = handler(self)
        if self.claim is None:
            payload.pop("claim", None)
        return payload


class ToolResult(BaseModel):
    """Bounded output from a tool, never arbitrary provider text."""

    tool_name: str
    status: ToolResultStatus
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class InvestigationReport(BaseModel):
    """The M1 report shape, ready for later evidence verification."""

    mission_id: UUID
    summary: str
    findings: list[Finding] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ExecutionProgress(BaseModel):
    """Backward-compatible durable cursor for opt-in iterative execution."""

    messages: list[ChatMessage] = Field(default_factory=list)
    pending: list[ToolCall] = Field(default_factory=list)
    rounds: int = 0
    max_rounds: int = Field(default=4, ge=1, le=20)
    in_flight: str | None = None
    final: CompletionResponse | None = None


class Mission(BaseModel):
    """State returned by the mission API."""

    id: UUID = Field(default_factory=uuid4)
    objective: str = Field(min_length=1, max_length=4_000)
    status: MissionStatus = MissionStatus.PENDING
    stage: InvestigationStage = InvestigationStage.VALIDATE
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    error: str | None = None
    tool_results: list[ToolResult] = Field(default_factory=list)
    plan: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    provider_name: str | None = None
    model_id: str | None = None
    last_stop_reason: str | None = None
    budget: MissionBudget = Field(default_factory=MissionBudget)
    report: InvestigationReport | None = None
    execution: ExecutionProgress | None = None
