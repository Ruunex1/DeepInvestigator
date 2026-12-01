"""Synchronous mission service used by the M1 API baseline."""

import json
from uuid import UUID

from deepinvestigator.domain.models import InvestigationReport, Mission, MissionStatus
from deepinvestigator.llm.models import ChatMessage, CompletionRequest, MessageRole
from deepinvestigator.llm.providers import LLMProvider, ProviderError
from deepinvestigator.tools.registry import ToolRegistry


class MissionNotFoundError(KeyError):
    """Raised when an API request references an unknown mission."""


class MissionService:
    """Coordinates one bounded LLM/tool turn and keeps mission state in memory."""

    def __init__(
        self,
        *,
        provider: LLMProvider,
        tools: ToolRegistry,
        model: str = "mock-model",
    ) -> None:
        self._provider = provider
        self._tools = tools
        self._model = model
        self._missions: dict[UUID, Mission] = {}

    def submit(self, objective: str) -> Mission:
        """Create and synchronously complete the M1 baseline mission."""
        mission = Mission(objective=objective)
        self._missions[mission.id] = mission
        messages = [ChatMessage(role=MessageRole.USER, content=objective)]

        try:
            first_response = self._provider.complete(
                CompletionRequest(
                    model=self._model,
                    messages=messages,
                    tools=self._tools.definitions,
                )
            )
            messages.append(ChatMessage(role=MessageRole.ASSISTANT, content=first_response.content))
            for call in first_response.tool_calls:
                result = self._tools.execute(call)
                mission.tool_results.append(result)
                messages.append(
                    ChatMessage(
                        role=MessageRole.TOOL,
                        content=json.dumps(result.model_dump(mode="json"), sort_keys=True),
                        tool_call_id=call.id,
                    )
                )

            final_response = (
                self._provider.complete(CompletionRequest(model=self._model, messages=messages))
                if first_response.tool_calls
                else first_response
            )
        except ProviderError as error:
            mission.status = MissionStatus.FAILED
            mission.error = str(error)
            return mission

        mission.status = MissionStatus.COMPLETED
        mission.report = InvestigationReport(
            mission_id=mission.id,
            summary=final_response.content,
            limitations=[
                "M1 uses a single bounded tool loop and does not retrieve external evidence.",
                "The default provider is deterministic and does not make network calls.",
            ],
        )
        return mission

    def get(self, mission_id: UUID) -> Mission:
        """Return a mission or raise a typed lookup error."""
        try:
            return self._missions[mission_id]
        except KeyError as error:
            raise MissionNotFoundError(str(mission_id)) from error

    def cancel(self, mission_id: UUID) -> Mission:
        """Cancel only an unfinished mission; M3 will provide asynchronous cancellation."""
        mission = self.get(mission_id)
        if mission.status is MissionStatus.PENDING:
            mission.status = MissionStatus.CANCELLED
        return mission

    def report(self, mission_id: UUID) -> InvestigationReport:
        """Return the report only after successful completion."""
        mission = self.get(mission_id)
        if mission.report is None:
            raise MissionNotFoundError(f"No report is available for mission {mission_id}")
        return mission.report
