"""Provider-neutral LLM port plus local implementations."""

import json
from collections.abc import Mapping
from typing import Any, Protocol

import httpx

from deepinvestigator.llm.models import (
    CompletionRequest,
    CompletionResponse,
    MessageRole,
    ToolCall,
)


class ProviderError(RuntimeError):
    """An LLM provider failed in a way the application can report safely."""


class LLMProvider(Protocol):
    """Stable application port; cloud and local adapters implement this."""

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        """Return a completed response for a bounded chat request."""


class MockLLMProvider:
    """Deterministic provider used by default in tests and local demos."""

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        has_tool_result = any(message.role is MessageRole.TOOL for message in request.messages)
        if not has_tool_result and any(tool.name == "echo_objective" for tool in request.tools):
            objective = next(
                message.content
                for message in reversed(request.messages)
                if message.role is MessageRole.USER
            )
            return CompletionResponse(
                tool_calls=[
                    ToolCall(
                        id="mock-tool-call-1",
                        name="echo_objective",
                        arguments={"objective": objective},
                    )
                ]
            )

        return CompletionResponse(
            content="Mock investigation completed after controlled tool execution.",
            input_tokens=12,
            output_tokens=8,
        )


class OllamaProvider:
    """Adapter for Ollama's documented local ``POST /api/chat`` endpoint."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 30.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [message.model_dump(exclude_none=True) for message in request.messages],
            "stream": False,
        }
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": tool.model_dump(),
                }
                for tool in request.tools
            ]

        try:
            response = httpx.post(
                f"{self._base_url}/api/chat",
                json=payload,
                timeout=self._timeout_seconds,
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise ProviderError("Ollama request failed") from error

        return self._parse_response(response.json())

    @staticmethod
    def _parse_response(payload: Mapping[str, Any]) -> CompletionResponse:
        message = payload.get("message")
        if not isinstance(message, Mapping):
            raise ProviderError("Ollama response did not include a message object")

        tool_calls = [
            OllamaProvider._parse_tool_call(raw_call, index)
            for index, raw_call in enumerate(message.get("tool_calls", []), start=1)
        ]
        return CompletionResponse(
            content=str(message.get("content", "")),
            tool_calls=tool_calls,
            input_tokens=_optional_int(payload.get("prompt_eval_count")),
            output_tokens=_optional_int(payload.get("eval_count")),
        )

    @staticmethod
    def _parse_tool_call(raw_call: Any, index: int) -> ToolCall:
        if not isinstance(raw_call, Mapping) or not isinstance(raw_call.get("function"), Mapping):
            raise ProviderError("Ollama returned an invalid tool call")
        function = raw_call["function"]
        arguments = function.get("arguments", {})
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError as error:
                raise ProviderError("Ollama returned invalid tool-call JSON") from error
        if not isinstance(arguments, dict):
            raise ProviderError("Ollama tool-call arguments must be an object")
        name = function.get("name")
        if not isinstance(name, str) or not name:
            raise ProviderError("Ollama tool call did not include a function name")
        return ToolCall(
            id=str(raw_call.get("id", f"ollama-tool-call-{index}")),
            name=name,
            arguments=arguments,
        )


def _optional_int(value: Any) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None
