"""Typed investigation contracts shared across application layers."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class MissionStatus(StrEnum):
    """Lifecycle states available in the synchronous M1 baseline."""

    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ToolResultStatus(StrEnum):
    """Outcome of a single controlled tool invocation."""

    SUCCESS = "success"
    FAILURE = "failure"


class Evidence(BaseModel):
    """A traceable piece of supporting information."""

    id: str
    source: str
    content: str


class Finding(BaseModel):
    """A conclusion explicitly categorized by its strength."""

    statement: str
    kind: str
    evidence_ids: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0, le=1)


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


class Mission(BaseModel):
    """State returned by the mission API."""

    id: UUID = Field(default_factory=uuid4)
    objective: str = Field(min_length=1, max_length=4_000)
    status: MissionStatus = MissionStatus.PENDING
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    error: str | None = None
    tool_results: list[ToolResult] = Field(default_factory=list)
    report: InvestigationReport | None = None
