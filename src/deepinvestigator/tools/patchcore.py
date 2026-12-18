"""Opaque-ID-only native PatchCore mission tool; no implicit training or fallback."""

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from deepinvestigator.domain.models import Evidence, ToolResult, ToolResultStatus
from deepinvestigator.llm.models import ToolDefinition
from deepinvestigator.vision.patchcore import PatchCoreDetector
from deepinvestigator.vision.service import VisionAssetCatalog


class InspectImageInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    asset_id: str = Field(pattern=r"^asset_[A-Za-z0-9_-]{1,120}$")


class InspectPatchCoreTool:
    definition = ToolDefinition(
        name="inspect_image",
        description=(
            "Inspect an approved opaque image asset using experimental PatchCore. "
            "Distances are not probabilities, diagnoses or causal explanations. "
            "No association with fictional factory records exists."
        ),
        parameters=InspectImageInput.model_json_schema(),
    )

    def __init__(self, detector: PatchCoreDetector, catalog: VisionAssetCatalog) -> None:
        if type(detector) is not PatchCoreDetector:
            raise ValueError("Native PatchCore detector required")
        self._detector, self._catalog = detector, catalog

    def inspect(self, arguments: Mapping[str, Any]) -> list[Evidence]:
        from deepinvestigator.services.evidence import collect_visual_evidence

        request = InspectImageInput.model_validate(dict(arguments))
        content = self._catalog.inspection_bytes(request.asset_id, self._detector.config.category)
        return collect_visual_evidence([], self._detector, [(request.asset_id, content)])

    def execute(self, arguments: Mapping[str, Any]) -> ToolResult:
        try:
            batch = self.inspect(arguments)
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.SUCCESS,
                output={
                    "observations": [
                        e.provenance.model_dump(mode="json")
                        for e in batch
                        if e.provenance is not None
                    ]
                },
            )
        except Exception:
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.FAILURE,
                error="Image inspection failed",
            )
