"""Typed provenance envelopes; no inference or storage side effects."""

import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from deepinvestigator.datasets.analytics import (
    AnalysisQuery,
    AnalysisResult,
    Provenance,
    RecordQuery,
)
from deepinvestigator.vision.detector import DetectorMetadata

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Identity = Annotated[str, Field(min_length=1, max_length=256)]


class StrictProvenance(Provenance):
    """Existing backend provenance plus validation at the promotion boundary."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    dataset_version: Identity
    manifest_sha256: Digest
    record_ids_sha256: Digest
    record_count: int = Field(ge=0, strict=True)
    record_ids: list[Identity] = Field(max_length=50)
    numerator: int | None = Field(ge=0, strict=True)
    denominator: int | None = Field(ge=0, strict=True)
    limitations: list[Annotated[str, Field(max_length=2000)]] = Field(max_length=50)
    calculation: str = Field(min_length=1, max_length=2000)
    missing_handling: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def consistent(self) -> "StrictProvenance":
        if self.source_table not in {
            "production_lines",
            "machines",
            "batches",
            "sensor_readings",
            "inspections",
            "maintenance_events",
            "incidents",
            "documents",
        }:
            raise ValueError("invalid source table")
        if self.record_ids != sorted(set(self.record_ids)):
            raise ValueError("invalid record identities")
        if len(self.record_ids) != min(50, self.record_count):
            raise ValueError("record count mismatch")
        if self.ids_truncated != (self.record_count > 50):
            raise ValueError("invalid truncation flag")
        if not self.ids_truncated:
            digest = hashlib.sha256(
                json.dumps(self.record_ids, separators=(",", ":")).encode()
            ).hexdigest()
            if digest != self.record_ids_sha256:
                raise ValueError("record digest mismatch")
        if self.numerator is not None and (
            self.denominator is None or self.numerator > self.denominator
        ):
            raise ValueError("invalid fraction")
        return self


class TypedAnalysisResult(AnalysisResult):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    valid_count: int = Field(ge=0)
    missing_count: int = Field(ge=0)
    provenance: StrictProvenance

    @model_validator(mode="after")
    def counts(self) -> "TypedAnalysisResult":
        if self.valid_count + self.missing_count != self.provenance.record_count:
            raise ValueError("sample count mismatch")
        return self


class DocumentProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modality: Literal["document"] = "document"
    document_id: Identity
    page_number: int | None = Field(default=None, ge=1)
    passage_id: Identity
    source_reference: str | None = None


class AnalyticsProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    modality: Literal["analytics"] = "analytics"
    query: AnalysisQuery | RecordQuery
    result: TypedAnalysisResult | None = None
    records: list[dict[str, str | int | float | None]] | None = Field(default=None, max_length=500)
    total_count: int | None = Field(default=None, ge=0)
    provenance: StrictProvenance

    @model_validator(mode="after")
    def envelope(self) -> "AnalyticsProvenance":
        if isinstance(self.query, AnalysisQuery):
            if self.result is None or self.records is not None or self.total_count is not None:
                raise ValueError("invalid statistics envelope")
            if not self.provenance.calculation.startswith(self.query.metric + ";"):
                raise ValueError("metric definition mismatch")
            table = "inspections" if self.query.metric == "defect_rate" else "sensor_readings"
            if self.provenance.source_table != table:
                raise ValueError("metric table mismatch")
            if self.result.provenance != self.provenance:
                raise ValueError("provenance mismatch")
        else:
            if self.result is not None or self.records is None or self.total_count is None:
                raise ValueError("invalid records envelope")
            if len(self.records) != self.provenance.record_count:
                raise ValueError("record count mismatch")
            if self.total_count < len(self.records):
                raise ValueError("total count mismatch")
        if self.query.filters != self.provenance.filters:
            raise ValueError("filter mismatch")
        return self


class VisualProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    modality: Literal["visual_anomaly"] = "visual_anomaly"
    asset_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    content_sha256: Digest
    detector: DetectorMetadata
    anomaly_score: float = Field(ge=0, allow_inf_nan=False)
    decision: Literal["normal", "anomalous"] | None
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    score_semantics: Literal["max patch nearest-neighbor distance; not a probability"] = (
        "max patch nearest-neighbor distance; not a probability"
    )
    limitations: list[str] = Field(min_length=1, max_length=50)
    localization_artifacts: list[Identity] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def decision_matches(self) -> "VisualProvenance":
        if not self.detector.detector_id.strip():
            raise ValueError("missing detector identity")
        threshold = self.detector.threshold
        expected = (
            None
            if threshold is None
            else ("anomalous" if self.anomaly_score >= threshold else "normal")
        )
        if self.decision != expected:
            raise ValueError("decision mismatch")
        if threshold is not None and not self.detector.calibration_id:
            raise ValueError("calibrated decision requires calibration identity")
        return self


EvidenceProvenance = Annotated[
    DocumentProvenance | AnalyticsProvenance | VisualProvenance, Field(discriminator="modality")
]
