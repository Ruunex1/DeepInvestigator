"""Explicit supported claims; snapshots bind all relevant provenance, not prose numbers."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from deepinvestigator.domain.provenance import AnalyticsProvenance, VisualProvenance


class DocumentClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: Literal["document"] = "document"
    statement: str = Field(min_length=1, max_length=4000)


class AnalyticsClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: Literal["analytics"] = "analytics"
    scope: Literal["observed_sample"] = "observed_sample"
    observation: AnalyticsProvenance

    @model_validator(mode="after")
    def statistics_only(self) -> "AnalyticsClaim":
        if self.observation.result is None:
            raise ValueError("Record-page claims are not implemented")
        return self


class VisualClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: Literal["visual_anomaly"] = "visual_anomaly"
    observation: VisualProvenance


StructuredClaim = Annotated[
    DocumentClaim | AnalyticsClaim | VisualClaim, Field(discriminator="type")
]
