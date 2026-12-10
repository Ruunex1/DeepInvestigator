"""Deterministic document evidence conversion and structural citation checks."""

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from deepinvestigator.domain.models import Evidence, Finding, ToolResult, ToolResultStatus
from deepinvestigator.retrieval.models import RetrievedPassage


class FindingProposal(Finding):
    """Strict model output; malformed proposals reject the complete envelope."""

    model_config = ConfigDict(extra="forbid", strict=True)


class FindingsOutput(BaseModel):
    """Provider-supplied proposals; never an authoritative evidence source."""

    model_config = ConfigDict(extra="forbid")
    findings: list[FindingProposal] = Field(max_length=50)


def collect_document_evidence(existing: list[Evidence], result: ToolResult) -> list[str]:
    """Validate the entire result before appending any new evidence."""
    if result.status is not ToolResultStatus.SUCCESS:
        return []
    if result.tool_name != "search_documents":
        return ["Invalid document search evidence payload."]
    passages = result.output.get("passages")
    if not isinstance(passages, list) or len(passages) > 10:
        return ["Invalid document search evidence payload."]
    by_id = {item.id: item for item in existing}
    pending: list[Evidence] = []
    for raw in passages:
        try:
            passage = RetrievedPassage.model_validate(raw, strict=True)
            if not all(
                (
                    passage.evidence_id.strip(),
                    passage.document_id.strip(),
                    passage.content.strip(),
                    passage.filename.strip(),
                )
            ):
                raise ValueError("empty evidence fields")
        except (ValidationError, ValueError):
            return ["Invalid document search evidence payload."]
        evidence = Evidence(
            id=passage.evidence_id,
            source=passage.source_reference or passage.filename,
            content=passage.content,
            document_id=passage.document_id,
            page_number=passage.page_number,
            filename=passage.filename,
            source_reference=passage.source_reference,
            retrieval_score=passage.score,
        )
        previous = by_id.get(evidence.id)
        if previous is None:
            pending.append(evidence)
            by_id[evidence.id] = evidence
        elif previous.model_dump(exclude={"retrieval_score"}) != evidence.model_dump(
            exclude={"retrieval_score"}
        ):
            return ["Conflicting document evidence identifier; original retained."]
    existing.extend(pending)
    return []


def verify_findings(findings: list[Finding], evidence: list[Evidence]) -> list[Finding]:
    """Retain nonempty, fully resolving citations, without asserting semantic support."""
    valid_ids = {item.id for item in evidence}
    accepted = []
    for finding in findings:
        ids = list(dict.fromkeys(finding.evidence_ids))
        if finding.statement.strip() and ids and set(ids) <= valid_ids:
            accepted.append(finding.model_copy(update={"evidence_ids": ids}))
    return accepted
