"""A small controlled tool registry for the M1 baseline."""

from collections.abc import Mapping
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from deepinvestigator.domain.models import Evidence, ToolResult, ToolResultStatus
from deepinvestigator.llm.models import ToolCall, ToolDefinition


class ControlledTool(Protocol):
    """Tools expose metadata and accept only validated structured inputs."""

    definition: ToolDefinition

    def execute(self, arguments: Mapping[str, Any]) -> ToolResult:
        """Run the tool and return a structured, bounded result."""


class EchoObjectiveInput(BaseModel):
    """Input contract for the safe demonstration tool."""

    objective: str


class EchoObjectiveTool:
    """Returns the submitted objective without external I/O or side effects."""

    definition = ToolDefinition(
        name="echo_objective",
        description="Return the mission objective for traceability during a demo.",
        parameters=EchoObjectiveInput.model_json_schema(),
    )

    def execute(self, arguments: Mapping[str, Any]) -> ToolResult:
        try:
            parsed = EchoObjectiveInput.model_validate(arguments)
        except ValidationError as error:
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.FAILURE,
                error="Invalid tool arguments",
                output={"validation_errors": error.errors(include_url=False)},
            )
        return ToolResult(
            tool_name=self.definition.name,
            status=ToolResultStatus.SUCCESS,
            output={"objective": parsed.objective},
        )


class ToolRegistry:
    """Allow-list that prevents an LLM from selecting arbitrary code."""

    def __init__(self, tools: list[ControlledTool]) -> None:
        self._tools = {tool.definition.name: tool for tool in tools}

    @property
    def definitions(self) -> list[ToolDefinition]:
        """Definitions that may be exposed to a provider."""
        return [tool.definition for tool in self._tools.values()]

    def execute(self, call: ToolCall) -> ToolResult:
        """Execute only a registered tool with the provider's structured arguments."""
        tool = self._tools.get(call.name)
        if tool is None:
            return ToolResult(
                tool_name=call.name,
                status=ToolResultStatus.FAILURE,
                error="Requested tool is not registered",
            )
        return tool.execute(call.arguments)

    def execute_mission(self, call: ToolCall, evidence: list[Evidence]) -> ToolResult:
        """Promote exact native implementations without a second execution."""
        from deepinvestigator.services.evidence import execute_native_evidence

        result = execute_native_evidence(self._tools.get(call.name), call.arguments, evidence)
        return result if result is not None else self.execute(call)

    def is_document_search(self, call: ToolCall) -> bool:
        """Only the native document-search implementation can yield document evidence."""
        from deepinvestigator.tools.documents import SearchDocumentsTool

        return type(self._tools.get(call.name)) is SearchDocumentsTool
