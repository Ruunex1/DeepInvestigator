"""Explicit opt-in mission composition; native resources initialized once per app."""

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from deepinvestigator.datasets.analytics import FactoryAnalytics
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.tools.documents import SearchDocumentsTool
from deepinvestigator.tools.registry import ControlledTool, ToolRegistry
from deepinvestigator.tools.structured_analytics import CalculateStatisticsTool, QueryDatasetTool


class MissionSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    iterative: bool = False
    max_steps: int = Field(default=10, ge=1, le=100)
    max_rounds: int = Field(default=4, ge=1, le=20)
    analytics_directory: Path | None = None
    vision_enabled: bool = False
    vision_config: Path | None = None
    vision_weights: Path | None = None
    vision_bank: Path | None = None
    vision_fit_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    vision_category: str | None = None
    vision_root: Path | None = None
    vision_manifest: Path | None = None

    @model_validator(mode="after")
    def enabled_configuration(self) -> "MissionSettings":
        if (self.analytics_directory is not None or self.vision_enabled) and not self.iterative:
            raise ValueError("Multimodal tools require explicit iterative execution")
        if self.vision_enabled and any(
            value is None
            for value in (
                self.vision_config,
                self.vision_weights,
                self.vision_bank,
                self.vision_fit_sha256,
                self.vision_category,
                self.vision_root,
                self.vision_manifest,
            )
        ):
            raise ValueError(
                "Enabled PatchCore requires approved config, weights, bank, fit and catalog"
            )
        return self

    @classmethod
    def from_environment(cls) -> "MissionSettings":
        values = {
            name: os.environ["DEEPINVESTIGATOR_MISSION_" + name.upper()]
            for name in cls.model_fields
            if "DEEPINVESTIGATOR_MISSION_" + name.upper() in os.environ
        }
        return cls.model_validate(values)


def multimodal_tools(
    settings: MissionSettings,
    retrieval: RetrievalService,
) -> tuple[ToolRegistry, FactoryAnalytics | None]:
    tools: list[ControlledTool] = [SearchDocumentsTool(retrieval)]
    analytics = None
    try:
        if settings.analytics_directory is not None:
            analytics = FactoryAnalytics(settings.analytics_directory)
            tools.extend([QueryDatasetTool(analytics), CalculateStatisticsTool(analytics)])
        if settings.vision_enabled:
            from deepinvestigator.tools.patchcore import InspectPatchCoreTool
            from deepinvestigator.vision.patchcore import PatchCoreConfig, PatchCoreDetector
            from deepinvestigator.vision.service import VisionAssetCatalog

            assert settings.vision_config and settings.vision_weights and settings.vision_bank
            assert settings.vision_root and settings.vision_manifest and settings.vision_fit_sha256
            if not all(
                path.is_file()
                for path in (
                    settings.vision_config,
                    settings.vision_weights,
                    settings.vision_bank,
                    settings.vision_manifest,
                )
            ):
                raise ValueError(
                    "Required approved PatchCore artifact is missing; no training fallback"
                )
            config = PatchCoreConfig.model_validate_json(settings.vision_config.read_text())
            if config.category != settings.vision_category:
                raise ValueError("PatchCore category configuration mismatch")
            detector = PatchCoreDetector.from_local_weights(config, settings.vision_weights)
            detector.load_bank(
                settings.vision_bank, fit_split_fingerprint=settings.vision_fit_sha256
            )
            if detector.metadata.threshold is None or not detector.metadata.calibration_id:
                raise ValueError("PatchCore bank requires persisted calibration")
            catalog = VisionAssetCatalog.from_private_manifest(
                settings.vision_root,
                settings.vision_manifest,
            )
            tools.append(InspectPatchCoreTool(detector, catalog))
        return ToolRegistry(tools), analytics
    except Exception:
        if analytics is not None:
            analytics.close()
        raise
