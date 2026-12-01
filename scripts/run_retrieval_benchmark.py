"""Run the small versioned retrieval benchmark against synthetic pages."""

import json
from pathlib import Path

from deepinvestigator.retrieval.metrics import recall_at_k, reciprocal_rank
from deepinvestigator.retrieval.service import RetrievalService

PAGES = ["Hydraulic pressure must remain below 200 bar.", "Inspect conveyor belt alignment weekly."]


def main() -> None:
    dataset = json.loads(Path("evals/datasets/retrieval_v1.json").read_text())
    service = RetrievalService(extractor=lambda _: PAGES)
    document = service.ingest_pdf("synthetic-manual.pdf", b"synthetic-manual-v1")
    gold_evidence_by_page = {
        case["expected_page"]: service.evidence_id_for_page(document.id, case["expected_page"])
        for case in dataset["cases"]
    }
    scores: list[tuple[float, float]] = []
    for case in dataset["cases"]:
        results = service.search(case["query"], limit=2)
        expected = gold_evidence_by_page[case["expected_page"]]
        identifiers = [result.evidence_id for result in results]
        scores.append(
            (recall_at_k(expected, identifiers, 2), reciprocal_rank(expected, identifiers))
        )
    print(
        {
            "recall_at_2": sum(score[0] for score in scores) / len(scores),
            "mrr": sum(score[1] for score in scores) / len(scores),
        }
    )


if __name__ == "__main__":
    main()
