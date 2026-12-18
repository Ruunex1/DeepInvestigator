"""Offline iterative workflow regressions using native echo tools."""

import json
from pathlib import Path

import pytest

from deepinvestigator.domain.models import Mission, MissionBudget, MissionStatus
from deepinvestigator.llm.models import CompletionRequest, CompletionResponse, MessageRole, ToolCall
from deepinvestigator.services.missions import FileCheckpointStore, MissionService
from deepinvestigator.tools.registry import EchoObjectiveTool, ToolRegistry


class ScriptedProvider:
    def __init__(self, batches: list[list[ToolCall]]) -> None:
        self.batches = batches
        self.requests: list[CompletionRequest] = []

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        self.requests.append(request.model_copy(deep=True))
        calls = self.batches.pop(0) if self.batches else []
        if calls and calls[0].arguments.get("objective") == "dependent":
            previous = json.loads(request.messages[-1].content)
            calls[0].arguments["objective"] = previous["output"]["objective"] + " next"
        return CompletionResponse(
            tool_calls=calls,
            content="" if calls else '{"findings": []}',
            input_tokens=1,
            output_tokens=1,
        )


def call(key: str = "a", objective: str = "first", name: str = "echo_objective") -> ToolCall:
    return ToolCall(id=key, name=name, arguments={"objective": objective})


def service(tmp_path: Path, provider: ScriptedProvider, **kwargs) -> MissionService:
    return MissionService(
        provider=provider,
        tools=ToolRegistry([EchoObjectiveTool()]),
        checkpoint_store=FileCheckpointStore(tmp_path),
        **kwargs,
    )


def test_successive_dependent_rounds(tmp_path):
    provider = ScriptedProvider([[call()], [call("b", "dependent"), call("c")]])
    mission = service(
        tmp_path, provider, iterative=True, default_budget=MissionBudget(max_steps=20)
    ).submit("inspect")
    assert mission.status is MissionStatus.COMPLETED, mission.error
    assert mission.tool_results[1].output["objective"] == "first next"
    assert mission.budget.tool_calls_used == 3
    assert [m.role for m in provider.requests[-1].messages] == [
        MessageRole.SYSTEM,
        MessageRole.USER,
        MessageRole.ASSISTANT,
        MessageRole.TOOL,
        MessageRole.ASSISTANT,
        MessageRole.TOOL,
        MessageRole.TOOL,
    ]
    assert all(request.tools for request in provider.requests)


def test_default_is_legacy(tmp_path):
    provider = ScriptedProvider([[call()]])
    mission = service(tmp_path, provider).submit("inspect")
    assert mission.status is MissionStatus.COMPLETED
    assert mission.execution is None
    assert len(provider.requests) == 2
    assert not provider.requests[-1].tools


def test_no_tools_needs_one_request(tmp_path):
    provider = ScriptedProvider([])
    assert service(tmp_path, provider, iterative=True).submit("inspect").status == "completed"
    assert len(provider.requests) == 1


def test_ollama_style_finalization_receives_schema_without_tools(tmp_path):
    provider = ScriptedProvider([[call()], [call("b", "dependent")]])
    provider.structured_finalization = True
    mission = service(
        tmp_path,
        provider,
        iterative=True,
        default_budget=MissionBudget(max_steps=10, max_retries=0),
    ).submit("inspect")
    assert mission.status is MissionStatus.COMPLETED
    assert len(provider.requests) == 3
    assert mission.budget.steps_used == 9
    assert mission.tool_results[1].output["objective"] == "first next"
    assert all(request.tools for request in provider.requests[:-1])
    assert not provider.requests[-1].tools
    assert provider.requests[-1].response_schema is not None


def test_valid_assessment_reused_without_extra_request(tmp_path):
    provider = ScriptedProvider([])
    provider.structured_finalization = True
    instance = service(tmp_path, provider, iterative=True)
    mission = instance.submit("No evidence")
    assert mission.status is MissionStatus.COMPLETED
    assert len(provider.requests) == 1
    assert instance._finalization_mode == "valid assessment reused"
    assert mission.findings == []


def test_valid_unsupported_assessment_still_fails_citation_check(tmp_path):
    class UnsupportedProvider(ScriptedProvider):
        def complete(self, request):
            self.requests.append(request.model_copy(deep=True))
            return CompletionResponse(
                content='{"findings":[{"statement":"Unsupported","kind":"document",'
                '"evidence_ids":["invented-id"]}]}'
            )

    provider = UnsupportedProvider([])
    provider.structured_finalization = True
    instance = service(tmp_path, provider, iterative=True)
    mission = instance.submit("inspect")
    assert len(provider.requests) == 1
    assert not mission.findings
    assert "Citation verification: invalid_input" in mission.errors[-1]


def test_budget_blocks_provider_before_in_flight_or_round_increment(tmp_path):
    provider = ScriptedProvider([])
    provider.structured_finalization = True
    mission = service(
        tmp_path,
        provider,
        iterative=True,
        default_budget=MissionBudget(max_steps=3, max_retries=0),
    ).submit("inspect")
    assert mission.status is MissionStatus.BUDGET_EXHAUSTED
    assert not provider.requests
    assert mission.execution.rounds == 0
    assert mission.execution.in_flight is None


def test_invalid_assessment_converts_with_trusted_tool_context(tmp_path):
    class InvalidDraftProvider(ScriptedProvider):
        def complete(self, request):
            if len(self.requests) == 1:
                self.requests.append(request.model_copy(deep=True))
                return CompletionResponse(content='{"findings": []};')
            return super().complete(request)

    provider = InvalidDraftProvider([[call()]])
    provider.structured_finalization = True
    instance = service(tmp_path, provider, iterative=True)
    mission = instance.submit("inspect")
    assert mission.status is MissionStatus.COMPLETED
    assert len(provider.requests) == 3
    final = provider.requests[-1]
    assert final.response_schema is not None and not final.tools
    assert final.messages[-2].content == '{"findings": []};'
    assert final.messages[-1].role is MessageRole.USER
    assert "exact returned evidence_ids" in final.messages[-1].content
    assert '"objective": "first"' in final.messages[3].content
    assert instance._finalization_mode == "schema-only conversion"


def test_finalization_reservation_skips_tool_without_in_flight_marker(tmp_path):
    provider = ScriptedProvider([[call(), call("b")]])
    provider.structured_finalization = True
    instance = service(
        tmp_path,
        provider,
        iterative=True,
        default_budget=MissionBudget(max_steps=7, max_retries=0),
    )
    mission = instance.submit("inspect")
    assert mission.status is MissionStatus.COMPLETED, mission.error
    assert mission.budget.tool_calls_used == 1
    assert mission.execution.in_flight is None
    assert mission.execution.rounds == len(provider.requests) == 2
    assert mission.tool_results[1].error == "Tool not executed: finalization capacity reserved"


@pytest.mark.parametrize(
    "budget,rounds,reason",
    [
        (MissionBudget(), 1, "Round"),
        (MissionBudget(max_steps=4), 4, "Step"),
        (MissionBudget(max_tool_calls=0), 4, "Tool-call"),
        (MissionBudget(max_tokens=2), 4, "Token"),
        (MissionBudget(max_elapsed_seconds=0.000000001), 4, "Elapsed-time"),
    ],
)
def test_budgets(tmp_path, budget, rounds, reason):
    provider = ScriptedProvider([[call()], [call("b")]])
    mission = service(
        tmp_path, provider, iterative=True, max_rounds=rounds, default_budget=budget
    ).submit("inspect")
    assert mission.status is MissionStatus.BUDGET_EXHAUSTED
    assert reason in mission.error
    assert mission.report is not None


def test_unknown_and_sanitized_failure(tmp_path):
    class BrokenEcho(EchoObjectiveTool):
        def execute(self, arguments):
            raise RuntimeError("SECRET")

    provider = ScriptedProvider([[call(name="unknown"), call("b")]])
    instance = service(tmp_path, provider, iterative=True)
    instance._tools = ToolRegistry([BrokenEcho()])
    mission = instance.submit("inspect")
    assert mission.status == "completed"
    assert mission.budget.tool_calls_used == 2
    assert all(result.status == "failure" for result in mission.tool_results)
    assert "SECRET" not in mission.model_dump_json()


def test_resume_durable_results_and_ambiguous_execution(tmp_path):
    class CrashProvider(ScriptedProvider):
        def complete(self, request):
            if self.requests:
                raise KeyboardInterrupt
            return super().complete(request)

    provider = CrashProvider([[call()]])
    instance = service(tmp_path, provider, iterative=True)
    mission = instance.create("inspect")
    with pytest.raises(KeyboardInterrupt):
        instance.run(mission.id)
    instance.interrupt(mission.id)
    restored = service(tmp_path, ScriptedProvider([]))
    result = restored.resume(mission.id)
    assert result.status == "failed"
    assert "ambiguous" in result.error
    assert result.budget.tool_calls_used == 1
    assert len(result.tool_results) == 1


def test_resume_completed_call_cursor(tmp_path):
    instance = service(tmp_path, ScriptedProvider([[call()]]), iterative=True, max_rounds=1)
    mission = instance.submit("inspect")
    mission.status = MissionStatus.INTERRUPTED
    mission.execution.max_rounds = 2
    instance._save(mission)
    result = service(tmp_path, ScriptedProvider([])).resume(mission.id)
    assert result.status == "completed"
    assert len(result.tool_results) == 1
    assert result.budget.tool_calls_used == 1


def test_old_checkpoint():
    mission = Mission.model_validate({"objective": "old checkpoint"})
    assert mission.execution is None


def test_ambiguous_tool_attempt_is_not_replayed(tmp_path):
    class InterruptedEcho(EchoObjectiveTool):
        def execute(self, arguments):
            raise KeyboardInterrupt

    instance = service(tmp_path, ScriptedProvider([[call()]]), iterative=True)
    instance._tools = ToolRegistry([InterruptedEcho()])
    mission = instance.create("inspect")
    with pytest.raises(KeyboardInterrupt):
        instance.run(mission.id)
    instance.interrupt(mission.id)
    provider = ScriptedProvider([])
    result = service(tmp_path, provider).resume(mission.id)
    assert result.status == "failed"
    assert "ambiguous" in result.error
    assert result.budget.tool_calls_used == 1
    assert not result.tool_results
    assert not provider.requests


def test_retry_budget_is_shared_across_rounds(tmp_path):
    from deepinvestigator.llm.providers import ProviderError

    class RetryProvider(ScriptedProvider):
        attempts = 0

        def complete(self, request):
            self.attempts += 1
            if self.attempts in {1, 3}:
                raise ProviderError("temporary", retryable=True)
            return super().complete(request)

    provider = RetryProvider([[call()]])
    result = service(tmp_path, provider, iterative=True).submit("inspect")
    assert result.status == "failed"
    assert result.budget.provider_retry_attempts == 1
    assert provider.attempts == 3
    assert result.budget.tokens_used == 2


def test_time_checked_after_tool_before_provider(tmp_path, monkeypatch):
    import deepinvestigator.services.missions as workflow

    clock = [0.0]
    monkeypatch.setattr(workflow, "monotonic", lambda: clock[0])

    class SlowEcho(EchoObjectiveTool):
        def execute(self, arguments):
            clock[0] = 31.0
            return super().execute(arguments)

    provider = ScriptedProvider([[call()]])
    instance = service(tmp_path, provider, iterative=True)
    instance._tools = ToolRegistry([SlowEcho()])
    result = instance.submit("inspect")
    assert result.status == "budget_exhausted"
    assert len(result.tool_results) == 1
    assert len(provider.requests) == 1


def test_resume_between_calls_in_same_batch(tmp_path):
    class PausingStore(FileCheckpointStore):
        paused = False

        def save(self, mission):
            super().save(mission)
            progress = mission.execution
            if (
                not self.paused
                and progress is not None
                and len(mission.tool_results) == 1
                and progress.pending
                and progress.in_flight is None
            ):
                self.paused = True
                raise KeyboardInterrupt

    instance = service(
        tmp_path,
        ScriptedProvider([[call(), call("b")]]),
        iterative=True,
        default_budget=MissionBudget(max_steps=20),
    )
    instance._store = PausingStore(tmp_path)
    mission = instance.create("inspect")
    with pytest.raises(KeyboardInterrupt):
        instance.run(mission.id)
    instance.interrupt(mission.id)
    result = service(tmp_path, ScriptedProvider([])).resume(mission.id)
    assert result.status == "completed"
    assert result.budget.tool_calls_used == 2
    assert len(result.tool_results) == 2
    assert [m.tool_call_id for m in result.execution.messages if m.role is MessageRole.TOOL] == [
        "a",
        "b",
    ]


def test_reused_call_id_rejected_across_rounds(tmp_path):
    provider = ScriptedProvider([[call()], [call()]])
    mission = service(tmp_path, provider, iterative=True).submit("inspect")
    assert mission.status == "failed"
    assert "reused" in mission.error
    assert mission.budget.tool_calls_used == 1


def test_iterative_non_json_final_records_diagnostic(tmp_path):
    class InvalidFinal(ScriptedProvider):
        def complete(self, request):
            return CompletionResponse(content="not JSON")

    mission = service(tmp_path, InvalidFinal([]), iterative=True).submit("inspect")
    assert not mission.findings
    assert any("JSON" in error for error in mission.errors)


def test_batch_capacity_checked_before_any_batch_execution(tmp_path):
    batches = [[call(f"{round_number}-{i}") for i in range(8)] for round_number in range(4)]
    provider = ScriptedProvider(batches)
    mission = service(
        tmp_path,
        provider,
        iterative=True,
        max_rounds=5,
        default_budget=MissionBudget(max_steps=100, max_tool_calls=100),
    ).submit("inspect")
    assert mission.status == "budget_exhausted"
    assert "capacity" in mission.error
    assert mission.budget.tool_calls_used == 24


def test_inconsistent_checkpoint_cursor_fails_closed(tmp_path):
    instance = service(tmp_path, ScriptedProvider([[call()]]), iterative=True, max_rounds=1)
    mission = instance.submit("inspect")
    mission.execution.pending = [call("unexpected")]
    mission.status = MissionStatus.INTERRUPTED
    instance._save(mission)
    restored = service(tmp_path, ScriptedProvider([])).resume(mission.id)
    assert restored.status == "failed"
    assert "cursor" in restored.error


def test_legacy_retries_remain_per_completion(tmp_path):
    from deepinvestigator.llm.providers import ProviderError

    class RetryEachRound(ScriptedProvider):
        attempts = 0

        def complete(self, request):
            self.attempts += 1
            if self.attempts in {1, 3}:
                raise ProviderError("temporary", retryable=True)
            return super().complete(request)

    provider = RetryEachRound([[call()]])
    mission = service(tmp_path, provider).submit("inspect")
    assert mission.status == "completed"
    assert mission.budget.provider_retry_attempts == 2


def test_legacy_last_allowed_execution_step_retains_result(tmp_path):
    mission = service(
        tmp_path, ScriptedProvider([[call()]]), default_budget=MissionBudget(max_steps=4)
    ).submit("inspect")
    assert mission.status == "budget_exhausted"
    assert len(mission.tool_results) == 1
    assert mission.budget.tool_calls_used == 1
