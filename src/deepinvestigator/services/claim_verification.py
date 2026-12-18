"""Deterministic claim verification. No inference, SQL, or natural-language number parsing."""

import json
import math
from dataclasses import dataclass
from typing import Literal

from pydantic import ValidationError

from deepinvestigator.datasets.analytics import AnalysisQuery
from deepinvestigator.domain.claims import AnalyticsClaim, VisualClaim
from deepinvestigator.domain.models import Evidence, Finding
from deepinvestigator.domain.provenance import AnalyticsProvenance, VisualProvenance


@dataclass(frozen=True)
class ClaimVerification:
    status: Literal["supported", "unsupported", "contradiction", "invalid_input", "error"]
    finding: Finding | None = None
    limitations: tuple[str, ...] = ()


def _equal(actual: object, expected: object) -> bool:
    if isinstance(expected, float):
        if isinstance(actual, bool) or not isinstance(actual, (float, int)):
            return False
        tolerance = min(1e-6, max(1e-9, abs(expected) * 1e-9))
        return math.isfinite(actual) and abs(actual - expected) <= tolerance
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and actual.keys() == expected.keys()
            and all(_equal(actual[key], value) for key, value in expected.items())
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(_equal(a, b) for a, b in zip(actual, expected, strict=True))
        )
    return type(actual) is type(expected) and actual == expected


def verify_typed_claim(finding: Finding, evidence: list[Evidence]) -> ClaimVerification:
    claim = finding.claim
    if not isinstance(claim, (AnalyticsClaim, VisualClaim)):
        return ClaimVerification("unsupported")
    if len(finding.evidence_ids) != 1 or len(evidence) != 1:
        return ClaimVerification("unsupported")
    if evidence[0].id != finding.evidence_ids[0]:
        return ClaimVerification("invalid_input")
    try:
        provenance = evidence[0].provenance
        expected_type = (
            AnalyticsProvenance if isinstance(claim, AnalyticsClaim) else VisualProvenance
        )
        if not isinstance(provenance, expected_type):
            return ClaimVerification("unsupported")
        # Revalidate checkpoint data and mutable nested models, not only constructor types.
        observed = expected_type.model_validate_json(provenance.model_dump_json())
        verified_claim = type(claim).model_validate_json(claim.model_dump_json())
        if not _equal(
            verified_claim.observation.model_dump(mode="json"), observed.model_dump(mode="json")
        ):
            return ClaimVerification("contradiction")
        if isinstance(observed, AnalyticsProvenance):
            result = observed.result
            if (
                result is None
                or result.value is None
                or not isinstance(observed.query, AnalysisQuery)
            ):
                return ClaimVerification("unsupported")
            source = observed.provenance
            scope = (
                "sampled inspections, not population defects"
                if (source.source_table == "inspections")
                else "observed records only"
            )
            statement = (
                f"Dataset {source.dataset_version}, table {source.source_table}: "
                f"{observed.query.metric}; group={result.group}; "
                f"filters={observed.query.filters.model_dump_json()}; "
                f"value={result.value} {source.unit}; numerator={source.numerator}; "
                f"denominator={source.denominator}; valid={result.valid_count}; "
                f"missing={result.missing_count}; {scope}."
            )
            limitations = tuple(
                source.limitations
                + [
                    source.missing_handling,
                    scope,
                    f"Observed valid_count={result.valid_count}; "
                    f"missing_count={result.missing_count}.",
                ]
            )
        else:
            statement = (
                f"Asset {observed.asset_id}: detector {observed.detector.detector_id} "
                f"recorded anomaly distance {observed.anomaly_score}, "
                f"threshold={observed.detector.threshold}, decision={observed.decision}; "
                f"{observed.score_semantics}. Not a defect diagnosis or causal explanation."
            )
            limitations = tuple(observed.limitations + [observed.score_semantics])
        # Never publish model-supplied prose, kind or confidence for typed detector/numeric claims.
        return ClaimVerification(
            "supported",
            finding.model_copy(
                update={
                    "statement": statement,
                    "kind": "observation",
                    "confidence": None,
                    "claim": verified_claim.model_copy(update={"observation": observed}),
                }
            ),
            limitations,
        )
    except (ValidationError, ValueError, TypeError):
        return ClaimVerification("invalid_input")
    except Exception:
        return ClaimVerification("error")


def claim_instructions() -> str:
    from deepinvestigator.services.grounding import FindingsOutput

    return (
        " For multimodal finalization return only the findings JSON envelope. Each numerical or "
        "visual finding must cite exactly one evidence ID and include claim.type (analytics or "
        "visual_anomaly) plus claim.observation copied from that observation WITHOUT evidence_id. "
        "Analytics scope is observed_sample only; record-page, causal, population, diagnosis, "
        "probability, localization and cross-dataset relationship claims are unsupported. "
        "The server replaces numerical/visual prose with verified deterministic statements. "
        "Document findings retain the existing statement/evidence_ids contract or an explicit "
        "document claim with matching statement. Supported final schema: "
        + json.dumps(FindingsOutput.model_json_schema(), separators=(",", ":"))
    )
