"""Controlled native tool wrapper for the M4 image-inspection service."""

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from deepinvestigator.domain.models import ToolResult, ToolResultStatus
from deepinvestigator.llm.models import ToolDefinition
from deepinvestigator.vision.service import ImageInspectionService, VisionError


class AnalyzeImageInput(BaseModel):
    """Only opaque asset IDs are accepted; callers cannot select filesystem paths."""

    asset_id: str = Field(pattern=r"^asset_[a-zA-Z0-9_-]+$")


class AnalyzeImageTool:
    """Return bounded, source-attributed image evidence."""

    definition = ToolDefinition(
        name="analyze_image",
        description="Analyze a registered industrial image using the configured local baseline.",
        parameters=AnalyzeImageInput.model_json_schema(),
    )

    def __init__(self, service: ImageInspectionService) -> None:
        self._service = service

    def execute(self, arguments: Mapping[str, Any]) -> ToolResult:
        try:
            parsed = AnalyzeImageInput.model_validate(arguments)
            observation = self._service.analyze(parsed.asset_id)
        except ValidationError as error:
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.FAILURE,
                error="Invalid tool arguments",
                output={"validation_errors": error.errors(include_url=False)},
            )
        except VisionError as error:
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.FAILURE,
                error=str(error),
            )
        return ToolResult(
            tool_name=self.definition.name,
            status=ToolResultStatus.SUCCESS,
            output=observation.model_dump(mode="json"),
        )
