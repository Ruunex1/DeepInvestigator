"""Offline contract tests for the Amazon Bedrock Converse provider."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from botocore.exceptions import ClientError

from deepinvestigator.domain.models import MissionBudget, MissionStatus
from deepinvestigator.llm.models import ChatMessage, CompletionRequest, MessageRole, ToolCall
from deepinvestigator.llm.providers import BedrockProvider, ProviderError
from deepinvestigator.services.missions import FileCheckpointStore, MissionService
from deepinvestigator.tools.registry import EchoObjectiveTool, ToolRegistry


class ScriptedClient:
    """No-network Bedrock client double that captures Converse payloads."""

    def __init__(self, outcomes: list[Any]) -> None:
        self._outcomes: Iterator[Any] = iter(outcomes)
        self.calls: list[dict[str, Any]] = []

    def converse(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        outcome = next(self._outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _response(*, content: list[dict[str, Any]], stop_reason: str = "end_turn") -> dict[str, Any]:
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": stop_reason,
        "usage": {"inputTokens": 11, "outputTokens": 7},
        "metrics": {"latencyMs": 123},
    }


def _request() -> CompletionRequest:
    return CompletionRequest(
        model="example-model",
        messages=[
            ChatMessage(role=MessageRole.SYSTEM, content="Use only tools."),
            ChatMessage(role=MessageRole.USER, content="Inspect the asset."),
        ],
        tools=ToolRegistry([EchoObjectiveTool()]).definitions,
    )


def test_bedrock_text_generation_converts_messages_tools_and_metrics() -> None:
    client = ScriptedClient([_response(content=[{"text": "Evidence-backed response."}])])
    provider = BedrockProvider(
        region_name="eu-north-1", max_tokens=256, temperature=0.2, top_p=0.9, client=client
    )

    response = provider.complete(_request())

    assert response.content == "Evidence-backed response."
    assert response.input_tokens == 11
    assert response.output_tokens == 7
    assert response.inference_latency_ms == 123
    assert response.stop_reason == "end_turn"
    assert client.calls[0]["system"] == [{"text": "Use only tools."}]
    assert client.calls[0]["inferenceConfig"] == {"maxTokens": 256, "temperature": 0.2, "topP": 0.9}
    assert client.calls[0]["toolConfig"]["tools"][0]["toolSpec"]["name"] == "echo_objective"


def test_bedrock_preserves_multiple_tool_calls_and_error_results() -> None:
    provider = BedrockProvider(region_name="eu-north-1", client=ScriptedClient([]))
    request = CompletionRequest(
        model="example-model",
        messages=[
            ChatMessage(role=MessageRole.USER, content="Inspect."),
            ChatMessage(
                role=MessageRole.ASSISTANT,
                tool_calls=[
                    ToolCall(id="call-one", name="echo_objective", arguments={"objective": "A"}),
                    ToolCall(id="call-two", name="echo_objective", arguments={"objective": "B"}),
                ],
            ),
            ChatMessage(
                role=MessageRole.TOOL,
                tool_call_id="call-one",
                content='{"status":"success","output":{"objective":"A"}}',
            ),
            ChatMessage(
                role=MessageRole.TOOL,
                tool_call_id="call-two",
                content='{"status":"failure","output":{},"error":"bad input"}',
            ),
        ],
    )

    payload = provider._to_converse_request(request)

    assistant_blocks = payload["messages"][1]["content"]
    assert [block["toolUse"]["toolUseId"] for block in assistant_blocks] == ["call-one", "call-two"]
    result_blocks = payload["messages"][2]["content"]
    assert [block["toolResult"]["toolUseId"] for block in result_blocks] == ["call-one", "call-two"]
    assert result_blocks[1]["toolResult"]["status"] == "error"


def test_bedrock_workflow_sends_assistant_tool_use_before_results(tmp_path: Path) -> None:
    client = ScriptedClient(
        [
            _response(
                content=[
                    {
                        "toolUse": {
                            "toolUseId": "call-1",
                            "name": "echo_objective",
                            "input": {"objective": "Inspect."},
                        }
                    },
                    {
                        "toolUse": {
                            "toolUseId": "call-2",
                            "name": "echo_objective",
                            "input": {"objective": "Inspect."},
                        }
                    },
                ],
                stop_reason="tool_use",
            ),
            _response(content=[{"text": "Investigation complete."}]),
        ]
    )
    service = MissionService(
        provider=BedrockProvider(region_name="eu-north-1", client=client),
        tools=ToolRegistry([EchoObjectiveTool()]),
        model="example-model",
        checkpoint_store=FileCheckpointStore(tmp_path),
    )

    mission = service.submit("Inspect.")

    assert mission.status is MissionStatus.COMPLETED
    assert len(mission.tool_results) == 2
    second_call = client.calls[1]["messages"]
    assert second_call[-2]["role"] == "assistant"
    assert second_call[-1]["role"] == "user"
    assert mission.provider_name == "bedrock"
    assert mission.last_stop_reason == "end_turn"
    assert mission.budget.provider_inference_latency_ms == 246
    assert mission.budget.application_elapsed_ms >= 0


def test_bedrock_authorization_error_is_permanent() -> None:
    client = ScriptedClient(
        [ClientError({"Error": {"Code": "AccessDeniedException", "Message": "hidden"}}, "Converse")]
    )

    with pytest.raises(ProviderError, match="not authorized or valid") as error:
        BedrockProvider(region_name="eu-north-1", client=client).complete(_request())

    assert not error.value.retryable


def test_bedrock_transient_failure_retries_only_within_mission_budget(tmp_path: Path) -> None:
    throttled = ClientError({"Error": {"Code": "ThrottlingException"}}, "Converse")
    client = ScriptedClient([throttled, _response(content=[{"text": "Recovered."}])])
    service = MissionService(
        provider=BedrockProvider(region_name="eu-north-1", client=client),
        tools=ToolRegistry([]),
        model="example-model",
        checkpoint_store=FileCheckpointStore(tmp_path),
        default_budget=MissionBudget(max_retries=1),
    )

    mission = service.submit("Recover once.")

    assert mission.status is MissionStatus.COMPLETED
    assert mission.budget.provider_retry_attempts == 1
    assert len(client.calls) == 2


@pytest.mark.parametrize("stop_reason", ["max_tokens", "content_filtered"])
def test_incomplete_bedrock_stop_reasons_cannot_complete_mission(
    tmp_path: Path, stop_reason: str
) -> None:
    client = ScriptedClient([_response(content=[{"text": "Partial."}], stop_reason=stop_reason)])
    service = MissionService(
        provider=BedrockProvider(region_name="eu-north-1", client=client),
        tools=ToolRegistry([]),
        model="example-model",
        checkpoint_store=FileCheckpointStore(tmp_path),
    )

    mission = service.submit("Do not claim partial output is complete.")

    assert mission.status is MissionStatus.FAILED
    assert mission.report is not None
    assert mission.report.summary == "Insufficient verified evidence to establish a conclusion."
    assert "Provider failure prevented completion." in mission.report.limitations
    assert mission.error is not None and stop_reason in mission.error


def test_bedrock_rejects_malformed_response_before_tool_execution() -> None:
    client = ScriptedClient([{"stopReason": "end_turn", "usage": {}, "metrics": {}}])

    with pytest.raises(ProviderError, match="did not include an assistant message"):
        BedrockProvider(region_name="eu-north-1", client=client).complete(_request())
