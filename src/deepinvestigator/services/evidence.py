"""Opt-in native execution/promotion boundary, independent of mission registration.

Collectors execute trusted implementations themselves; caller-supplied ToolResult
payloads and tool-name lookalikes are never sufficient authority.
"""

import hashlib
import io
import json
from collections.abc import Mapping
from typing import Any

from PIL import Image

from deepinvestigator.datasets.analytics import AnalysisQuery, RecordQuery
from deepinvestigator.datasets.factory import TABLES
from deepinvestigator.domain.models import Evidence, ToolResult, ToolResultStatus
from deepinvestigator.domain.provenance import (
    AnalyticsProvenance,
    StrictProvenance,
    TypedAnalysisResult,
    VisualProvenance,
)
from deepinvestigator.tools.structured_analytics import CalculateStatisticsTool, QueryDatasetTool
from deepinvestigator.vision.detector import DetectionResult, fingerprint
from deepinvestigator.vision.patchcore import PatchCoreDetector


def _merge(existing: list[Evidence], batch: list[Evidence]) -> None:
    by_id = {item.id: item for item in existing}
    pending = []
    for item in batch:
        previous = by_id.get(item.id)
        if previous is not None and previous != item:
            raise ValueError("Conflicting immutable evidence; original retained")
        if previous is None:
            pending.append(item)
            by_id[item.id] = item
    existing.extend(pending)


def collect_analytics_evidence(
    existing: list[Evidence],
    tool: QueryDatasetTool | CalculateStatisticsTool,
    arguments: Mapping[str, Any],
) -> list[Evidence]:
    """Execute a native adapter and atomically promote its complete validated batch."""
    if type(tool) not in (QueryDatasetTool, CalculateStatisticsTool):
        raise ValueError("Untrusted analytics implementation")
    query = (
        RecordQuery.model_validate(dict(arguments))
        if type(tool) is QueryDatasetTool
        else AnalysisQuery.model_validate(dict(arguments))
    )
    result = tool.execute(arguments)
    if result.status is not ToolResultStatus.SUCCESS or result.error is not None:
        raise ValueError("Native analytics execution failed")
    # Reject NaN/Infinity even inside records or nested backend payloads.
    raw = json.loads(json.dumps(result.output, allow_nan=False))
    envelopes: list[AnalyticsProvenance] = []
    if isinstance(query, RecordQuery):
        if set(raw) != {"rows", "total_count", "provenance"}:
            raise ValueError("Invalid records result")
        provenance = StrictProvenance.model_validate(raw["provenance"])
        if provenance.source_table != query.table:
            raise ValueError("Table mismatch")
        model = TABLES[query.table]
        record_ids = []
        for row in raw["rows"]:
            model.model_validate(row)
            record_ids.append(row[model.id_field])
        if sorted(record_ids)[:50] != provenance.record_ids or len(set(record_ids)) != len(
            record_ids
        ):
            raise ValueError("Row provenance mismatch")
        envelopes.append(
            AnalyticsProvenance(
                query=query,
                records=raw["rows"],
                total_count=raw["total_count"],
                provenance=provenance,
            )
        )
    else:
        if set(raw) != {"results"} or not isinstance(raw["results"], list):
            raise ValueError("Invalid statistics result")
        if len(raw["results"]) > 500:
            raise ValueError("Statistics batch too large")
        for item in raw["results"]:
            parsed = TypedAnalysisResult.model_validate(item)
            envelopes.append(
                AnalyticsProvenance(
                    query=query,
                    result=parsed,
                    provenance=parsed.provenance,
                )
            )
    batch = []
    for envelope in envelopes:
        provenance = envelope.provenance
        if (
            provenance.dataset_version != tool._analytics.dataset_version
            or provenance.manifest_sha256 != tool._analytics.manifest_sha256
        ):
            raise ValueError("Dataset identity mismatch")
        identity = {
            "dataset": provenance.dataset_version,
            "manifest": provenance.manifest_sha256,
            "query": query.model_dump(mode="json"),
            "group": envelope.result.group if envelope.result is not None else None,
        }
        batch.append(
            Evidence(
                id="analytics-" + fingerprint(identity),
                source=provenance.dataset_version,
                content="Native structured analytics observation; not a causal conclusion.",
                provenance=envelope,
            )
        )
    _merge(existing, batch)
    return batch


def collect_visual_evidence(
    existing: list[Evidence],
    detector: PatchCoreDetector,
    assets: list[tuple[str, bytes]],
) -> list[Evidence]:
    """Inspect supplied image bytes with native PatchCore; never accept model payloads.

    This is not a registered mission tool. No maps are persisted here, so no
    localization artifacts are claimed. Asset IDs must be opaque caller-owned IDs.
    """
    if type(detector) is not PatchCoreDetector:
        raise ValueError("Untrusted detector implementation")
    if not 1 <= len(assets) <= 10:
        raise ValueError("Invalid visual batch size")
    batch = []
    for asset_id, content in assets:
        if not content or len(content) > 20_000_000:
            raise ValueError("Invalid image size")
        try:
            with Image.open(io.BytesIO(content)) as image:
                if image.width * image.height > 20_000_000:
                    raise ValueError("Image dimensions exceed inspection limit")
                image.load()
                result = detector.predict(image)
                if (result.image_width, result.image_height) != image.size:
                    raise ValueError("Detector image dimensions mismatch")
        except OSError:
            raise ValueError("Invalid visual asset") from None
        parsed = DetectionResult.model_validate(result.model_dump())
        if parsed.metadata != detector.metadata:
            raise ValueError("Detector identity mismatch")
        provenance = VisualProvenance(
            asset_id=asset_id,
            content_sha256=hashlib.sha256(content).hexdigest(),
            detector=parsed.metadata,
            anomaly_score=parsed.anomaly_score,
            decision=parsed.prediction,
            image_width=parsed.image_width,
            image_height=parsed.image_height,
            limitations=parsed.limitations
            + [
                "Anomaly distance is not a defect diagnosis or probability.",
                "No association with synthetic factory records is established.",
            ],
        )
        identity = {
            "asset": asset_id,
            "content": provenance.content_sha256,
            "detector": provenance.detector.model_dump(mode="json"),
        }
        batch.append(
            Evidence(
                id="visual-anomaly-" + fingerprint(identity),
                source=asset_id,
                content="Native image-level anomaly observation; not a defect diagnosis.",
                provenance=provenance,
            )
        )
    _merge(existing, batch)
    return batch


def execute_native_evidence(
    tool: object,
    arguments: Mapping[str, Any],
    existing: list[Evidence],
) -> ToolResult | None:
    """Single execution, staged promotion, bounded provider output; None means ordinary dispatch."""
    from deepinvestigator.tools.patchcore import InspectPatchCoreTool

    if type(tool) not in (QueryDatasetTool, CalculateStatisticsTool, InspectPatchCoreTool):
        return None
    assert isinstance(tool, (QueryDatasetTool, CalculateStatisticsTool, InspectPatchCoreTool))
    if type(tool) is CalculateStatisticsTool:
        try:
            AnalysisQuery.model_validate(dict(arguments))
        except (ValueError, TypeError):
            metric = arguments.get("metric")
            if metric not in ("violation_count", "violation_rate") and (
                arguments.get("unit") is not None or arguments.get("threshold") is not None
            ):
                reason = (
                    "Invalid statistics arguments: omit unit and threshold for count "
                    "and other non-violation metrics"
                )
            else:
                reason = "Invalid statistics arguments: check metric, filters, unit, and threshold"
            return ToolResult(
                tool_name=tool.definition.name, status=ToolResultStatus.FAILURE, error=reason
            )
    try:
        batch = (
            tool.inspect(arguments)
            if isinstance(tool, InspectPatchCoreTool)
            else collect_analytics_evidence([], tool, arguments)
        )
        output = {
            "evidence_ids": list(dict.fromkeys(item.id for item in batch)),
            "observations": [
                {"evidence_id": item.id, **item.provenance.model_dump(mode="json")}
                for item in batch
                if item.provenance is not None
            ],
        }
        if len(json.dumps(output, allow_nan=False).encode()) > 65_536:
            raise ValueError("Provider result exceeds bound")
        _merge(existing, batch)
        return ToolResult(
            tool_name=tool.definition.name, status=ToolResultStatus.SUCCESS, output=output
        )
    except Exception:
        return ToolResult(
            tool_name=tool.definition.name,
            status=ToolResultStatus.FAILURE,
            error="Native evidence execution or validation failed",
        )
