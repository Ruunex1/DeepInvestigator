"""Typed, versioned evaluation contracts."""

from typing import Literal

from pydantic import BaseModel, Field


class EvaluationCase(BaseModel):
    """A public reference mission without private answers beyond evidence IDs."""

    id: str = Field(pattern=r"^m5_[0-9]{3}$")
    split: Literal["development", "heldout"]
    category: Literal[
        "document_retrieval", "ambiguous", "missing_evidence", "tool_failure", "prompt_injection"
    ]
    objective: str = Field(min_length=1)
    expected_evidence_pages: list[int] = Field(default_factory=list)
    answerable: bool
    simulated_failure: bool = False


class BaselineMetrics(BaseModel):
    """Metrics with explicit denominators and no invented semantic judgments."""

    baseline: str
    missions_evaluated: int = Field(ge=0)
    task_successes: int = Field(ge=0)
    task_success_rate: float = Field(ge=0, le=1)
    citations_checked: int = Field(ge=0)
    correct_citations: int = Field(ge=0)
    citation_correctness: float | None = Field(default=None, ge=0, le=1)
    factual_claims: int = Field(ge=0)
    unsupported_claims: int = Field(ge=0)
    unsupported_claim_rate: float | None = Field(default=None, ge=0, le=1)
    tool_calls: int = Field(ge=0)
    successful_tool_calls: int = Field(ge=0)
    tool_success_rate: float | None = Field(default=None, ge=0, le=1)
    latency_p50_ms: float = Field(ge=0)
    latency_p95_ms: float = Field(ge=0)
    tokens_used: int = Field(ge=0)
    estimated_cost_usd: float = Field(ge=0)


class BaselineRun(BaseModel):
    """Machine-readable summary of one deterministic local baseline."""

    metrics: BaselineMetrics
    configuration: dict[str, str | int | float | bool]
    limitations: list[str]
