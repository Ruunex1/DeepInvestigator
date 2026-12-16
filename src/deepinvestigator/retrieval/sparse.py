"""Deterministic BM25 Okapi ranking and reciprocal-rank fusion."""

import math
import re
from collections import Counter
from collections.abc import Sequence

from deepinvestigator.retrieval.models import RetrievedPassage

K1 = 1.5
B = 0.75
RRF_CONSTANT = 60
SPARSE_VERSION = "bm25-okapi-v1"
# Keep hyphenated error codes, underscored identifiers, decimals and unit suffixes.
TECHNICAL_TOKEN = re.compile(r"[a-z0-9]+(?:[._/-][a-z0-9]+)*", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    """Case-fold technical tokens without stemming or dropping digits."""
    return [match.group().casefold() for match in TECHNICAL_TOKEN.finditer(text)]


class BM25Index:
    """Chunk-level BM25; update only after ingestion succeeds."""

    def __init__(self) -> None:
        self.term_frequencies: dict[str, Counter[str]] = {}
        self.document_frequencies: Counter[str] = Counter()
        self.lengths: dict[str, int] = {}
        self.total_length = 0

    @property
    def document_count(self) -> int:
        return len(self.lengths)

    def add(self, evidence_id: str, content: str) -> None:
        if evidence_id in self.lengths:
            return
        frequencies = Counter(tokenize(content))
        length = sum(frequencies.values())
        self.term_frequencies[evidence_id] = frequencies
        self.lengths[evidence_id] = length
        self.total_length += length
        self.document_frequencies.update(frequencies.keys())

    def score(self, evidence_id: str, query: str) -> float:
        """Use non-negative Robertson/Sparck Jones IDF: log(1 + (N-df+0.5)/(df+0.5))."""
        if not self.document_count or not self.total_length:
            return 0.0
        frequencies = self.term_frequencies[evidence_id]
        average_length = self.total_length / self.document_count
        normalization = K1 * (1 - B + B * self.lengths[evidence_id] / average_length)
        result = 0.0
        for term in set(tokenize(query)):
            count = frequencies[term]
            if not count:
                continue
            df = self.document_frequencies[term]
            idf = math.log1p((self.document_count - df + 0.5) / (df + 0.5))
            result += idf * count * (K1 + 1) / (count + normalization)
        return result


def reciprocal_rank_fusion(
    dense: Sequence[RetrievedPassage], sparse: Sequence[RetrievedPassage], limit: int
) -> list[RetrievedPassage]:
    """Fuse one-based ranks, deduplicating by evidence ID; scores are not confidence."""
    scores: dict[str, float] = {}
    passages: dict[str, RetrievedPassage] = {}
    for branch in (dense, sparse):
        seen: set[str] = set()
        for rank, passage in enumerate(branch, start=1):
            if passage.evidence_id in seen:
                continue
            seen.add(passage.evidence_id)
            passages.setdefault(passage.evidence_id, passage)
            scores[passage.evidence_id] = scores.get(passage.evidence_id, 0.0) + 1 / (
                RRF_CONSTANT + rank
            )
    ranked = sorted(scores, key=lambda evidence_id: (-scores[evidence_id], evidence_id))[:limit]
    return [
        passages[evidence_id].model_copy(update={"score": scores[evidence_id]})
        for evidence_id in ranked
    ]
