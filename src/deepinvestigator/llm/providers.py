"""Provider-neutral LLM port plus local and Amazon Bedrock implementations."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from time import monotonic
from types import MappingProxyType
from typing import Any, Protocol

import boto3  # type: ignore[import-untyped]
import httpx
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]
from pydantic import ValidationError

from deepinvestigator.llm.models import (
    ChatMessage,
    CompletionRequest,
    CompletionResponse,
    MessageRole,
    ToolCall,
)


class ProviderError(RuntimeError):
    """An LLM provider failed in a way the application can report safely."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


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
                ],
                provider_name="mock",
                model_id=request.model,
                stop_reason="tool_use",
            )

        return CompletionResponse(
            content="Mock investigation completed after controlled tool execution.",
            input_tokens=12,
            output_tokens=8,
            provider_name="mock",
            model_id=request.model,
            stop_reason="end_turn",
        )


@dataclass(frozen=True)
class OllamaStructuredOptions:
    """Opt-in local chat controls; ordinary mission requests remain unchanged."""

    schema: Mapping[str, Any]
    generation: Mapping[str, int | float]
    keep_alive: str
    truncate: bool = False
    shift: bool = False

    def __post_init__(self) -> None:
        if (
            self.schema.get("type") != "object"
            or self.schema.get("additionalProperties") is not False
        ):
            raise ValueError("Structured Ollama output requires a closed object schema")
        try:
            json.dumps(self.schema)
        except (TypeError, ValueError) as exc:
            raise ValueError("Ollama output schema is not JSON serializable") from exc
        bounds = {
            "temperature": (0, 2),
            "seed": (0, 2**31 - 1),
            "num_ctx": (1, 131_072),
            "num_predict": (1, 4_096),
            "num_gpu": (0, 256),
            "num_thread": (1, 256),
        }
        if set(self.generation) != set(bounds):
            raise ValueError("Ollama generation options must specify the supported six keys")
        for key, value in self.generation.items():
            minimum, maximum = bounds[key]
            if key == "temperature":
                valid = type(value) in (int, float) and minimum <= value <= maximum
            else:
                valid = type(value) is int and minimum <= value <= maximum
            if not valid:
                raise ValueError(f"Invalid Ollama generation option: {key}")
        if not re.fullmatch(r"[1-9][0-9]*[smh]", self.keep_alive):
            raise ValueError("Ollama keep_alive must be a positive duration such as 5m")
        if self.truncate is not False or self.shift is not False:
            raise ValueError("Structured Ollama experiments must refuse context truncation")
        object.__setattr__(self, "schema", MappingProxyType(json.loads(json.dumps(self.schema))))
        object.__setattr__(self, "generation", MappingProxyType(dict(self.generation)))


class OllamaProvider:
    """Adapter for Ollama's documented local ``POST /api/chat`` endpoint."""

    structured_finalization = True

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 30.0,
        structured: OllamaStructuredOptions | None = None,
        generation: Mapping[str, int | float] | None = None,
        keep_alive: str | None = None,
        post: Callable[..., httpx.Response] | None = None,
    ) -> None:
        if structured is not None and not 1 <= timeout_seconds <= 180:
            raise ValueError("Structured Ollama timeout must be between 1 and 180 seconds")
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._structured = structured
        if generation is not None:
            # Reuse the established bounds without forcing structured final output.
            OllamaStructuredOptions(
                {"type": "object", "additionalProperties": False}, generation, keep_alive or "5m"
            )
        if structured is not None and (generation is not None or keep_alive is not None):
            raise ValueError("Structured and ordinary generation controls cannot be combined")
        self._generation = dict(generation) if generation is not None else None
        self._keep_alive = keep_alive
        self._post = post

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": self._wire_messages(request.messages),
            "stream": False,
        }
        if self._generation is not None:
            payload["options"] = self._generation
        if self._keep_alive is not None:
            payload["keep_alive"] = self._keep_alive
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": tool.model_dump(),
                }
                for tool in request.tools
            ]
        if request.response_schema is not None:
            if request.tools:
                raise ProviderError("Ollama response schemas cannot accompany tool selection")
            if (
                self._structured is not None
                and dict(self._structured.schema) != request.response_schema
            ):
                raise ProviderError("Conflicting Ollama response schemas")
            payload["format"] = request.response_schema
        if self._structured is not None:
            if request.tools:
                raise ProviderError("Structured Ollama verification does not permit tools")
            payload.update(
                {
                    "format": dict(self._structured.schema),
                    "options": dict(self._structured.generation),
                    "keep_alive": self._structured.keep_alive,
                    "truncate": False,
                    "shift": False,
                }
            )

        started = monotonic()
        try:
            response = (self._post or httpx.post)(
                f"{self._base_url}/api/chat",
                json=payload,
                timeout=self._timeout_seconds,
            )
            response.raise_for_status()
        except httpx.TimeoutException as error:
            raise ProviderError("Ollama request timed out", retryable=True) from error
        except httpx.HTTPStatusError as error:
            retryable = self._structured is None or error.response.status_code >= 500
            raise ProviderError("Ollama request failed", retryable=retryable) from error
        except httpx.HTTPError as error:
            raise ProviderError("Ollama request failed", retryable=True) from error

        try:
            body = response.json()
        except ValueError as exc:
            if self._structured is not None:
                raise ProviderError("Ollama returned malformed JSON") from exc
            raise
        return self._parse_response(
            body,
            model_id=request.model,
            request_latency_ms=_elapsed_ms(started),
            strict=self._structured is not None,
        )

    @staticmethod
    def _wire_messages(messages: list[ChatMessage]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        pending: dict[str, str] = {}
        for message in messages:
            wire: dict[str, Any] = {"role": message.role.value}
            if message.content or message.role is MessageRole.TOOL:
                wire["content"] = message.content
            if message.role is MessageRole.ASSISTANT and message.tool_calls:
                if pending:
                    raise ProviderError("Missing Ollama tool results")
                wire["tool_calls"] = []
                for call in message.tool_calls:
                    if call.id in pending:
                        raise ProviderError("Duplicate Ollama tool-call ID")
                    pending[call.id] = call.name
                    wire["tool_calls"].append(
                        {
                            "type": "function",
                            "function": {"name": call.name, "arguments": call.arguments},
                        }
                    )
            elif message.role is MessageRole.TOOL:
                if message.tool_call_id not in pending:
                    raise ProviderError("Unmatched Ollama tool result")
                wire["tool_name"] = pending.pop(message.tool_call_id)
            elif pending:
                raise ProviderError("Missing Ollama tool results")
            output.append(wire)
        if pending:
            raise ProviderError("Missing Ollama tool results")
        return output

    @staticmethod
    def _parse_response(
        payload: Mapping[str, Any],
        *,
        model_id: str | None = None,
        request_latency_ms: int | None = None,
        strict: bool = False,
    ) -> CompletionResponse:
        if strict and not isinstance(payload, Mapping):
            raise ProviderError("Ollama returned a non-object response")
        if strict and (
            payload.get("done") is not True
            or payload.get("done_reason") != "stop"
            or payload.get("model") != model_id
            or any(
                type(payload.get(key)) is not int or payload[key] < 0
                for key in ("load_duration", "total_duration", "prompt_eval_count", "eval_count")
            )
        ):
            raise ProviderError("Ollama response was incomplete or from a different model")
        message = payload.get("message")
        if not isinstance(message, Mapping):
            raise ProviderError("Ollama response did not include a message object")
        if strict and (
            not isinstance(message.get("content"), str)
            or len(message["content"].encode("utf-8")) > 8_192
            or message.get("tool_calls")
            or message.get("thinking")
        ):
            raise ProviderError("Ollama returned invalid structured content")

        tool_calls = [
            OllamaProvider._parse_tool_call(raw_call, index)
            for index, raw_call in enumerate(message.get("tool_calls", []), start=1)
        ]
        return CompletionResponse(
            content=str(message.get("content", "")),
            tool_calls=tool_calls,
            input_tokens=_optional_int(payload.get("prompt_eval_count")),
            output_tokens=_optional_int(payload.get("eval_count")),
            provider_name="ollama",
            model_id=model_id,
            stop_reason="tool_use" if tool_calls else "end_turn",
            request_latency_ms=request_latency_ms,
            load_duration_ns=_optional_int(payload.get("load_duration")) if strict else None,
            server_total_duration_ns=_optional_int(payload.get("total_duration"))
            if strict
            else None,
            provider_done_reason=payload.get("done_reason") if strict else None,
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


class BedrockProvider:
    """Amazon Bedrock Converse adapter using Boto3's standard credential chain.

    Botocore retries are deliberately disabled. ``MissionService`` is the only
    retry owner, so each retry is visible in the mission budget and cannot
    multiply with SDK retries.
    """

    _RETRYABLE_CODES = {
        "ModelNotReadyException",
        "ModelTimeoutException",
        "ServiceUnavailableException",
        "ThrottlingException",
    }
    _PERMANENT_CODES = {
        "AccessDeniedException",
        "ResourceNotFoundException",
        "ValidationException",
    }

    def __init__(
        self,
        *,
        region_name: str,
        max_tokens: int = 512,
        temperature: float | None = None,
        top_p: float | None = None,
        timeout_seconds: float = 30.0,
        client: Any | None = None,
    ) -> None:
        if not region_name:
            raise ValueError("Bedrock region must not be empty")
        if not 1 <= max_tokens <= 4_096:
            raise ValueError("Bedrock max_tokens must be between 1 and 4096")
        if temperature is not None and not 0 <= temperature <= 1:
            raise ValueError("Bedrock temperature must be between 0 and 1")
        if top_p is not None and not 0 < top_p <= 1:
            raise ValueError("Bedrock top_p must be greater than 0 and at most 1")
        if not 1 <= timeout_seconds <= 120:
            raise ValueError("Bedrock timeout_seconds must be between 1 and 120")

        self._max_tokens = max_tokens
        self._temperature = temperature
        self._top_p = top_p
        self._client = client or boto3.client(
            "bedrock-runtime",
            region_name=region_name,
            config=Config(
                connect_timeout=timeout_seconds,
                read_timeout=timeout_seconds,
                retries={"mode": "standard", "total_max_attempts": 1},
            ),
        )

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        payload = self._to_converse_request(request)
        started = monotonic()
        try:
            response = self._client.converse(**payload)
        except ClientError as error:
            raise self._provider_error_from_client_error(error) from error
        except BotoCoreError as error:
            raise ProviderError("Bedrock connection failed", retryable=True) from error

        parsed = self._parse_response(response, model_id=request.model)
        return parsed.model_copy(update={"request_latency_ms": _elapsed_ms(started)})

    def _to_converse_request(self, request: CompletionRequest) -> dict[str, Any]:
        system: list[dict[str, str]] = []
        messages: list[dict[str, Any]] = []
        outstanding_tool_ids: set[str] = set()
        index = 0

        while index < len(request.messages):
            message = request.messages[index]
            if message.role is MessageRole.SYSTEM:
                system.append({"text": message.content})
                index += 1
                continue
            if message.role is MessageRole.TOOL:
                tool_blocks, index = self._tool_result_blocks(
                    request.messages, index, outstanding_tool_ids
                )
                messages.append({"role": "user", "content": tool_blocks})
                outstanding_tool_ids.clear()
                continue
            if outstanding_tool_ids:
                raise ProviderError(
                    "Bedrock tool-use messages are missing corresponding tool results"
                )
            messages.append(self._message_to_bedrock(message, outstanding_tool_ids))
            index += 1

        if outstanding_tool_ids:
            raise ProviderError("Bedrock tool-use messages are missing corresponding tool results")

        payload: dict[str, Any] = {
            "modelId": request.model,
            "messages": messages,
            "inferenceConfig": {"maxTokens": self._max_tokens},
        }
        if system:
            payload["system"] = system
        if self._temperature is not None:
            payload["inferenceConfig"]["temperature"] = self._temperature
        if self._top_p is not None:
            payload["inferenceConfig"]["topP"] = self._top_p
        if request.tools:
            payload["toolConfig"] = {
                "tools": [
                    {
                        "toolSpec": {
                            "name": tool.name,
                            "description": tool.description,
                            "inputSchema": {"json": tool.parameters},
                        }
                    }
                    for tool in request.tools
                ]
            }
        return payload

    @staticmethod
    def _message_to_bedrock(message: ChatMessage, outstanding_tool_ids: set[str]) -> dict[str, Any]:
        role = "assistant" if message.role is MessageRole.ASSISTANT else "user"
        content: list[dict[str, Any]] = []
        if message.content:
            content.append({"text": message.content})
        for call in message.tool_calls:
            if call.id in outstanding_tool_ids:
                raise ProviderError("Bedrock assistant response repeated a tool-call ID")
            outstanding_tool_ids.add(call.id)
            content.append(
                {
                    "toolUse": {
                        "toolUseId": call.id,
                        "name": call.name,
                        "input": call.arguments,
                    }
                }
            )
        if not content:
            raise ProviderError("Bedrock message content must not be empty")
        return {"role": role, "content": content}

    @staticmethod
    def _tool_result_blocks(
        messages: list[ChatMessage], index: int, outstanding_tool_ids: set[str]
    ) -> tuple[list[dict[str, Any]], int]:
        blocks: list[dict[str, Any]] = []
        returned_ids: set[str] = set()
        while index < len(messages) and messages[index].role is MessageRole.TOOL:
            message = messages[index]
            if message.tool_call_id is None or message.tool_call_id not in outstanding_tool_ids:
                raise ProviderError("Bedrock tool result does not match an assistant tool call")
            if message.tool_call_id in returned_ids:
                raise ProviderError("Bedrock tool result repeated a tool-call ID")
            returned_ids.add(message.tool_call_id)
            try:
                raw_result = json.loads(message.content)
            except json.JSONDecodeError as error:
                raise ProviderError("Tool result was not valid JSON") from error
            if not isinstance(raw_result, Mapping):
                raise ProviderError("Tool result must be a JSON object")
            output = raw_result.get("output", {})
            if not isinstance(output, Mapping):
                raise ProviderError("Tool result output must be a JSON object")
            status = "success" if raw_result.get("status") == "success" else "error"
            result_content: dict[str, Any] = {"json": dict(output)}
            if status == "error" and raw_result.get("error"):
                result_content = {"json": {"output": dict(output), "error": raw_result["error"]}}
            blocks.append(
                {
                    "toolResult": {
                        "toolUseId": message.tool_call_id,
                        "content": [result_content],
                        "status": status,
                    }
                }
            )
            index += 1
        if returned_ids != outstanding_tool_ids:
            raise ProviderError("Bedrock tool results did not cover every assistant tool call")
        return blocks, index

    @staticmethod
    def _parse_response(payload: Any, *, model_id: str) -> CompletionResponse:
        if not isinstance(payload, Mapping):
            raise ProviderError("Bedrock returned an invalid response")
        output = payload.get("output")
        if not isinstance(output, Mapping) or not isinstance(output.get("message"), Mapping):
            raise ProviderError("Bedrock response did not include an assistant message")
        message = output["message"]
        if message.get("role") != "assistant" or not isinstance(message.get("content"), list):
            raise ProviderError("Bedrock response contained an invalid assistant message")

        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in message["content"]:
            if not isinstance(block, Mapping):
                raise ProviderError("Bedrock response contained an invalid content block")
            if isinstance(block.get("text"), str):
                text_parts.append(block["text"])
                continue
            tool_use = block.get("toolUse")
            if isinstance(tool_use, Mapping):
                try:
                    tool_calls.append(
                        ToolCall.model_validate(
                            {
                                "id": tool_use.get("toolUseId"),
                                "name": tool_use.get("name"),
                                "arguments": tool_use.get("input", {}),
                            }
                        )
                    )
                except ValidationError as error:
                    raise ProviderError(
                        "Bedrock response contained an invalid tool call"
                    ) from error
                continue
            raise ProviderError("Bedrock response contained an unsupported content block")

        stop_reason = payload.get("stopReason")
        if not isinstance(stop_reason, str):
            raise ProviderError("Bedrock response did not include a stop reason")
        if stop_reason == "tool_use" and not tool_calls:
            raise ProviderError("Bedrock stopped for tool use without returning a tool call")
        if tool_calls and stop_reason != "tool_use":
            raise ProviderError("Bedrock returned tool calls without a tool-use stop reason")
        usage = payload.get("usage", {})
        metrics = payload.get("metrics", {})
        if not isinstance(usage, Mapping) or not isinstance(metrics, Mapping):
            raise ProviderError("Bedrock response contained invalid usage metrics")
        return CompletionResponse(
            content="".join(text_parts),
            tool_calls=tool_calls,
            input_tokens=_optional_int(usage.get("inputTokens")),
            output_tokens=_optional_int(usage.get("outputTokens")),
            provider_name="bedrock",
            model_id=model_id,
            stop_reason=stop_reason,
            inference_latency_ms=_optional_int(metrics.get("latencyMs")),
        )

    @classmethod
    def _provider_error_from_client_error(cls, error: ClientError) -> ProviderError:
        code = str(error.response.get("Error", {}).get("Code", "Unknown"))
        if code in cls._RETRYABLE_CODES:
            return ProviderError("Bedrock transient request failure", retryable=True)
        if code in cls._PERMANENT_CODES:
            return ProviderError("Bedrock request was not authorized or valid")
        return ProviderError("Bedrock request failed")


def _optional_int(value: Any) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None


def _elapsed_ms(started: float) -> int:
    return round((monotonic() - started) * 1_000)
