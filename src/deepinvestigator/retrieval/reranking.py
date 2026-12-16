"""Optional batched relevance scoring, independent of candidate retrieval."""

import math
from collections.abc import Sequence
from typing import Protocol

from deepinvestigator.retrieval.models import RetrievedPassage


class RerankingError(RuntimeError):
    """Explicit model loading or inference failure; never silently fall back."""


class Reranker(Protocol):
    identity: str

    def score_many(self, query: str, passages: Sequence[str]) -> list[float]: ...


def rerank(
    backend: Reranker, query: str, candidates: Sequence[RetrievedPassage]
) -> list[RetrievedPassage]:
    by_id: dict[str, RetrievedPassage] = {}
    for passage in candidates:
        by_id.setdefault(passage.evidence_id, passage)
    unique = list(by_id.values())
    if not unique:
        return []
    try:
        scores = backend.score_many(query, [p.content for p in unique])
        if len(scores) != len(unique) or not all(
            isinstance(s, (float, int)) and not isinstance(s, bool) and math.isfinite(s)
            for s in scores
        ):
            raise ValueError("Expected one finite relevance score per passage")
        ranked = sorted(enumerate(scores), key=lambda item: (-item[1], item[0]))
        return [unique[i].model_copy(update={"reranker_score": score}) for i, score in ranked]
    except Exception as error:
        raise RerankingError("Reranker failed or returned invalid scores") from error
