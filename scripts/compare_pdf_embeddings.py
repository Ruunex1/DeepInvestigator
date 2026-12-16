"""Run one controlled five-mode PDF comparison into a fresh ignored directory."""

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
from deepinvestigator.retrieval.cross_encoder import FINGERPRINTS as RERANKER_FINGERPRINTS
from deepinvestigator.retrieval.cross_encoder import CrossEncoderReranker
from deepinvestigator.retrieval.minilm import FINGERPRINTS, REVISION, MiniLMEmbedder
from deepinvestigator.retrieval.service import HashingDenseEmbedder
from deepinvestigator.retrieval.sparse import K1, RRF_CONSTANT, SPARSE_VERSION, B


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
    reranker = CrossEncoderReranker()
    for name, mode, embedder in (
        ("hashing-dense-v1", "dense", HashingDenseEmbedder()),
        ("minilm-l6-v2", "dense", MiniLMEmbedder()),
        (SPARSE_VERSION, "sparse", None),
        ("minilm-bm25-rrf-v1", "hybrid", MiniLMEmbedder()),
        ("minilm-bm25-cross-encoder", "hybrid", MiniLMEmbedder()),
    ):
        started = perf_counter()
        index = build_pdf_corpus_index(args.corpus, embedder=embedder, mode=mode)
        indexing_seconds = perf_counter() - started
        if name == "hashing-dense-v1":
            validate_manifest(args.manifest, index.manifest)
        enabled = name == "minilm-bm25-cross-encoder"
        index.service.reranker = reranker if enabled else None
        # Warm query path before measuring the identical case set.
        index.service.search(cases[0].query, limit=args.top_k)
        before_reranking = reranker.inference_seconds
        started = perf_counter()
        report = run_pdf_benchmark(index, cases, split=args.split, top_k=args.top_k)
        latency_seconds = (perf_counter() - started) / report.metrics.cases_evaluated
        results[name] = {
            "reranker_identity": reranker.identity if enabled else None,
            "reranker_artifact_sha256": RERANKER_FINGERPRINTS if enabled else None,
            "reranking_seconds_mean": (reranker.inference_seconds - before_reranking)
            / report.metrics.cases_evaluated,
            "reranker_truncated_pairs": reranker.truncated_inputs if enabled else 0,
            "mrr_at_5": sum(
                next(
                    (
                        1 / rank
                        for rank, passage in enumerate(case["retrieved_passages"], 1)
                        if f"{passage['filename']}:p{passage['page_number']}"
                        in case["expected_passages"]
                    ),
                    0.0,
                )
                for case in report.cases
                if case["expected_passages"]
            )
            / sum(bool(case["expected_passages"]) for case in report.cases),
            "report": report.model_dump(mode="json"),
            "indexing_seconds": indexing_seconds,
            "warm_query_seconds_mean": latency_seconds,
            "retrieval_mode": mode,
            "embedding_identity": index.service.embedding_identity,
            "bm25": {"version": SPARSE_VERSION, "k1": K1, "b": B} if mode != "dense" else None,
            "rrf_constant": RRF_CONSTANT if mode == "hybrid" else None,
            "candidate_depth": 20 if mode == "hybrid" else None,
            "model_revision": REVISION if mode != "sparse" and name != "hashing-dense-v1" else None,
            "artifact_sha256": FINGERPRINTS
            if mode != "sparse" and name != "hashing-dense-v1"
            else None,
            "truncated_inputs": embedder.truncated_inputs
            if isinstance(embedder, MiniLMEmbedder)
            else None,
        }
    args.output_dir.mkdir(parents=True)
    (args.output_dir / "comparison.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )
    print(args.output_dir / "comparison.json")


if __name__ == "__main__":
    main()
