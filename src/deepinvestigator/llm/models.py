"""Provider-neutral chat and tool-call contracts."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class MessageRole(StrEnum):
    """Roles accepted by the provider-neutral chat contract."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ChatMessage(BaseModel):
    """A bounded chat message."""

    role: MessageRole
    content: str = ""
    tool_call_id: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list, max_length=8)


class ToolDefinition(BaseModel):
    """The JSON-schema-facing declaration made available to an LLM."""

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    description: str = Field(min_length=1, max_length=1_000)
    parameters: dict[str, Any]


class ToolCall(BaseModel):
    """A provider request to invoke one declared tool."""

    id: str = Field(min_length=1, max_length=128)
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    arguments: dict[str, Any] = Field(default_factory=dict)


class CompletionRequest(BaseModel):
    """Input to a provider adapter."""

    model: str = Field(min_length=1, max_length=256)
    messages: list[ChatMessage] = Field(min_length=1, max_length=32)
    tools: list[ToolDefinition] = Field(default_factory=list, max_length=8)
    # Optional capability hint: local Ollama enforces it; other adapters currently
    # ignore it and retain their existing prompt-only behavior.
    response_schema: dict[str, Any] | None = None


class CompletionResponse(BaseModel):
    """Normalized completed provider output."""

    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    provider_name: str = Field(default="unknown", min_length=1, max_length=64)
    model_id: str | None = Field(default=None, min_length=1, max_length=256)
    stop_reason: str | None = Field(default=None, min_length=1, max_length=64)
    inference_latency_ms: int | None = Field(default=None, ge=0)
    request_latency_ms: int | None = Field(default=None, ge=0)
    # Optional Ollama experiment telemetry; existing providers leave these unset.
    load_duration_ns: int | None = Field(default=None, ge=0)
    server_total_duration_ns: int | None = Field(default=None, ge=0)
    provider_done_reason: str | None = Field(default=None, min_length=1, max_length=64)
