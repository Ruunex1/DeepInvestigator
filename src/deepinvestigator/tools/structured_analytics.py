"""Opt-in native adapters for fictional, read-only factory analytics."""

import json
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from deepinvestigator.datasets.analytics import AnalysisQuery, FactoryAnalytics, RecordQuery
from deepinvestigator.domain.models import ToolResult, ToolResultStatus
from deepinvestigator.llm.models import ToolDefinition


class QueryDatasetTool:
    """Return a bounded page of validated operational records."""

    definition = ToolDefinition(
        name="query_dataset",
        description=(
            "Read fictional factory records from an allowlisted table. "
            "Filter by machine, line, batch, sensor or half-open UTC time range where supported; "
            "results are sorted by record ID and paginated (maximum 500 rows). "
            "Returns dataset identity and source-record provenance. No SQL or filesystem paths."
        ),
        parameters=RecordQuery.model_json_schema(),
    )

    def __init__(self, analytics: FactoryAnalytics) -> None:
        self._analytics = analytics

    def execute(self, arguments: Mapping[str, Any]) -> ToolResult:
        try:
            request = RecordQuery.model_validate_json(json.dumps(dict(arguments)), strict=True)
        except (ValidationError, TypeError, ValueError):
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.FAILURE,
                error="Invalid tool arguments",
            )
        try:
            result = self._analytics.records(request)
        except ValueError:
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.FAILURE,
                error="Unsupported dataset query",
            )
        except Exception:
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.FAILURE,
                error="Dataset query failed",
            )
        return ToolResult(
            tool_name=self.definition.name,
            status=ToolResultStatus.SUCCESS,
            output=result.model_dump(mode="json"),
        )


class CalculateStatisticsTool:
    """Compute supported, unit-safe statistics without access to SQL."""

    definition = ToolDefinition(
        name="calculate_statistics",
        description=(
            "Calculate descriptive sensor statistics, valid/missing counts, sampled-inspection "
            "defect rates, or strict threshold violation counts/rates on fictional records. "
            "Optional grouping by machine, line or sensor. Use exact machine_id/line_id "
            "identifiers returned by records or documents, not descriptive names. "
            "Count includes missing readings; valid_count excludes them. "
            "Omit unit and threshold for count and other non-violation metrics; "
            "violation_count/violation_rate require both. "
            "Returns numerator, denominator, units, dataset identity and provenance. "
            "Inspection rates are sample rates, not population reject rates or causal conclusions."
        ),
        parameters=AnalysisQuery.model_json_schema(),
    )

    def __init__(self, analytics: FactoryAnalytics) -> None:
        self._analytics = analytics

    def execute(self, arguments: Mapping[str, Any]) -> ToolResult:
        try:
            request = AnalysisQuery.model_validate_json(json.dumps(dict(arguments)), strict=True)
        except (ValidationError, TypeError, ValueError):
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.FAILURE,
                error="Invalid tool arguments",
            )
        try:
            results = self._analytics.analyze(request)
        except ValueError:
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.FAILURE,
                error="Unsupported statistical query",
            )
        except Exception:
            return ToolResult(
                tool_name=self.definition.name,
                status=ToolResultStatus.FAILURE,
                error="Statistical query failed",
            )
        return ToolResult(
            tool_name=self.definition.name,
            status=ToolResultStatus.SUCCESS,
            output={"results": [result.model_dump(mode="json") for result in results]},
        )
