"""Transparent retrieval metrics for versioned evaluation cases."""


def recall_at_k(expected_id: str, retrieved_ids: list[str], k: int) -> float:
    return float(expected_id in retrieved_ids[:k])


def reciprocal_rank(expected_id: str, retrieved_ids: list[str]) -> float:
    for position, evidence_id in enumerate(retrieved_ids, start=1):
        if evidence_id == expected_id:
            return 1 / position
    return 0.0
