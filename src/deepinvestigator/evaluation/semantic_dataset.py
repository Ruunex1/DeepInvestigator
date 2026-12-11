"""Typed development cases with references isolated from verifier input."""

import json
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from deepinvestigator.semantic import SemanticVerdict, VerificationRequest


class SemanticReference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    verdict: SemanticVerdict
    rationale: str = Field(min_length=1, max_length=2000, pattern=r"\S")


class SemanticCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(pattern=r"^sg_[0-9]{3}$")
    category: str = Field(min_length=1, max_length=80)
    split: Literal["development"]
    request: VerificationRequest
    reference: SemanticReference

    @model_validator(mode="after")
    def evidence_for_definitive_label(self) -> Self:
        if self.reference.verdict is not SemanticVerdict.INSUFFICIENT and not self.request.evidence:
            raise ValueError("A definitive semantic label requires cited evidence")
        return self

    def verifier_input(self) -> VerificationRequest:
        """Return only claim and evidence, never annotation fields or case ID."""
        return self.request.model_copy(deep=True)


class SemanticDataset(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal["semantic-grounding-dev-v1"]
    cases: tuple[SemanticCase, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_cases(self) -> Self:
        ids = [case.id for case in self.cases]
        if len(set(ids)) != len(ids):
            raise ValueError("Case IDs must be unique")
        return self


def load_semantic_dataset(path: Path) -> SemanticDataset:
    return SemanticDataset.model_validate(json.loads(path.read_text(encoding="utf-8")))
