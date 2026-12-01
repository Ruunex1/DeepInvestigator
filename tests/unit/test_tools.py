"""Tests for the controlled M1 tool registry."""

from deepinvestigator.domain.models import ToolResultStatus
from deepinvestigator.llm.models import ToolCall
from deepinvestigator.tools.registry import EchoObjectiveTool, ToolRegistry


def test_registry_rejects_unknown_tool_without_execution() -> None:
    """A model cannot escape the allow-list by inventing a tool name."""
    result = ToolRegistry([EchoObjectiveTool()]).execute(
        ToolCall(id="call-1", name="delete_everything", arguments={})
    )

    assert result.status is ToolResultStatus.FAILURE
    assert result.error == "Requested tool is not registered"


def test_tool_returns_structured_validation_failure() -> None:
    """Invalid arguments are reported as data rather than raising to the model loop."""
    result = EchoObjectiveTool().execute({"unexpected": "value"})

    assert result.status is ToolResultStatus.FAILURE
    assert result.error == "Invalid tool arguments"
    assert result.output["validation_errors"][0]["loc"] == ("objective",)
