"""Run one controlled hashing/MiniLM comparison into a fresh ignored directory."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from deepinvestigator.evaluation.pdf_benchmark import (
    build_pdf_corpus_index,
    load_pdf_cases,
    run_pdf_benchmark,
    validate_manifest,
)
from deepinvestigator.retrieval.minilm import FINGERPRINTS, REVISION, MiniLMEmbedder
from deepinvestigator.retrieval.service import HashingDenseEmbedder


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=Path("data/corpus"))
    parser.add_argument("--dataset", type=Path, default=Path("evals/datasets/pdf_manuals_v1.jsonl"))
    parser.add_argument("--manifest", type=Path, default=Path("evals/datasets/pdf_corpus_v1.json"))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=("development", "heldout"), default="heldout")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    if args.output_dir.exists():
        parser.error("output directory already exists; choose a fresh ignored directory")
    cases = load_pdf_cases(args.dataset)
    results = {}
    for name, embedder in (
        ("hashing-dense-v1", HashingDenseEmbedder()),
        ("minilm-l6-v2", MiniLMEmbedder()),
    ):
        started = perf_counter()
        index = build_pdf_corpus_index(args.corpus, embedder=embedder)
        indexing_seconds = perf_counter() - started
        if name == "hashing-dense-v1":
            validate_manifest(args.manifest, index.manifest)
        # Warm query path before measuring the identical case set.
        index.service.search(cases[0].query, limit=args.top_k)
        started = perf_counter()
        report = run_pdf_benchmark(index, cases, split=args.split, top_k=args.top_k)
        latency_seconds = (perf_counter() - started) / report.metrics.cases_evaluated
        results[name] = {
            "report": report.model_dump(mode="json"),
            "indexing_seconds": indexing_seconds,
            "warm_query_seconds_mean": latency_seconds,
            "model_revision": REVISION if name == "minilm-l6-v2" else None,
            "artifact_sha256": FINGERPRINTS if name == "minilm-l6-v2" else None,
            "truncated_inputs": embedder.truncated_inputs if name == "minilm-l6-v2" else None,
        }
    args.output_dir.mkdir(parents=True)
    (args.output_dir / "comparison.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )
    print(args.output_dir / "comparison.json")


if __name__ == "__main__":
    main()
