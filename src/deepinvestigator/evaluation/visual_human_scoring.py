"""Human-entered semantic scoring; no model judge and no inferred reference answers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from deepinvestigator.evaluation.visual_observations import (
    FrozenEvaluation,
    HumanReference,
    ratio,
    sha,
    write_json,
)
from deepinvestigator.vision.language import Contract


class ClaimReview(Contract):
    source: str
    claim: str = Field(min_length=1, max_length=1000)
    verdict: Literal["pending", "supported", "unsupported", "unassessable"] = "pending"


class OutputReview(Contract):
    asset_id: str
    reviewed: bool = False
    reviewer: str = Field(default="", max_length=200)
    claims: tuple[ClaimReview, ...] = Field(default=(), max_length=100)
    useful_covered_indices: tuple[int, ...] = ()
    abstention_appropriate: bool | None = None


def scoring_template(run: Path, frozen: FrozenEvaluation, refs: Path) -> None:
    records = [
        json.loads(line) for line in (run / "records.private.jsonl").read_text().splitlines()
    ]
    rows = []
    for row in records:
        content = row["result"].get("content")
        claims = []
        if content:
            if content["description"]:
                claims.append(ClaimReview(source="description", claim=content["description"]))
            claims.extend(
                ClaimReview(source=f"observation_{i}", claim=o["text"])
                for i, o in enumerate(content["observations"])
            )
        rows.append(
            OutputReview(asset_id=row["asset_id"], claims=tuple(claims)).model_dump(mode="json")
        )
    from deepinvestigator.vision.detector import fingerprint

    write_json(
        run / "human-scoring.template.private.json",
        {
            "freeze_id": fingerprint(frozen.model_dump(mode="json")),
            "records_hash": sha(run / "records.private.jsonl"),
            "references_hash": sha(refs),
            "instructions": "Inspect originals and references; split compound claims; "
            "retain every description/observation source including duplicates. "
            "Mark pending claims and reviewed flags manually. Never use a VLM judge.",
            "reviews": rows,
        },
    )


def human_metrics(
    records: list[dict[str, Any]], refs: list[HumanReference], reviews: list[OutputReview]
) -> dict[str, Any]:
    if len(reviews) != len(records) or {r.asset_id for r in reviews} != {
        r["asset_id"] for r in records
    }:
        raise ValueError("human scoring membership mismatch")
    by_id = {r.asset_id: r for r in reviews}
    reference = {r.asset_id: r for r in refs}
    supported = unsupported = unassessable = useful = useful_total = appropriate = abstained = 0
    for row in records:
        review, ref = by_id[row["asset_id"]], reference[row["asset_id"]]
        if not review.reviewed or not review.reviewer.strip():
            raise ValueError("human output review incomplete")
        content = row["result"].get("content")
        sources = set()
        if content:
            sources = {f"observation_{i}" for i in range(len(content["observations"]))}
            if content["description"]:
                sources.add("description")
        if {c.source for c in review.claims} != sources or any(
            c.verdict == "pending" for c in review.claims
        ):
            raise ValueError("every output source requires completed atomic claim judgments")
        supported += sum(c.verdict == "supported" for c in review.claims)
        unsupported += sum(c.verdict == "unsupported" for c in review.claims)
        unassessable += sum(c.verdict == "unassessable" for c in review.claims)
        covered = review.useful_covered_indices
        if (
            len(set(covered)) != len(covered)
            or any(i < 0 or i >= len(ref.useful_observations) for i in covered)
            or (not content and covered)
        ):
            raise ValueError("invalid useful observation coverage")
        useful += len(covered)
        useful_total += len(ref.useful_observations)
        if content and content["status"] == "abstained":
            if review.abstention_appropriate is None:
                raise ValueError("abstention appropriateness requires human judgment")
            abstained += 1
            appropriate += review.abstention_appropriate
    total = supported + unsupported + unassessable
    return {
        "human_reviewed_assets": len(reviews),
        "atomic_claims": total,
        "supported": supported,
        "unsupported": unsupported,
        "unassessable": unassessable,
        "supported_claim_rate": ratio(supported, total),
        "unsupported_claim_rate": ratio(unsupported, total),
        "useful_covered": useful,
        "useful_reference_total": useful_total,
        "useful_coverage": ratio(useful, useful_total),
        "appropriate_abstentions": appropriate,
        "judged_abstentions": abstained,
        "abstention_appropriateness": ratio(appropriate, abstained),
        "independent_review": "not inferred; report reviewer relationship separately",
    }
