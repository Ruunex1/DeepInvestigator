"""Build a fresh local PDF index and run the separate PDF-backed retrieval benchmark."""

from __future__ import annotations

import argparse
from pathlib import Path

from deepinvestigator.evaluation.pdf_benchmark import (
    build_pdf_corpus_index,
    load_pdf_cases,
    run_pdf_benchmark,
    validate_manifest,
    write_manifest,
    write_pdf_report,
)
from deepinvestigator.storage.s3_documents import S3PdfSource


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=Path("data/corpus"))
    parser.add_argument(
        "--s3-bucket",
        help="Optional read-only S3 bucket from which to sync PDFs before indexing.",
    )
    parser.add_argument(
        "--s3-prefix",
        default="documents/manuals/",
        help="S3 prefix allowed for PDF synchronization (default: documents/manuals/).",
    )
    parser.add_argument(
        "--s3-region",
        default="eu-north-1",
        help="AWS region for the optional S3 source (default: eu-north-1).",
    )
    parser.add_argument("--dataset", type=Path, default=Path("evals/datasets/pdf_manuals_v1.jsonl"))
    parser.add_argument("--manifest", type=Path, default=Path("evals/datasets/pdf_corpus_v1.json"))
    parser.add_argument("--write-manifest", action="store_true")
    parser.add_argument("--split", choices=("development", "heldout"), default="heldout")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument(
        "--output", type=Path, default=Path("evals/reports/pdf_manuals_v1_report.json")
    )
    arguments = parser.parse_args()
    if arguments.s3_bucket:
        S3PdfSource(
            bucket=arguments.s3_bucket,
            prefix=arguments.s3_prefix,
            region_name=arguments.s3_region,
        ).sync_to_directory(arguments.corpus)
    index = build_pdf_corpus_index(arguments.corpus)
    if arguments.write_manifest:
        write_manifest(arguments.manifest, index.manifest)
    else:
        validate_manifest(arguments.manifest, index.manifest)
    report = run_pdf_benchmark(
        index, load_pdf_cases(arguments.dataset), split=arguments.split, top_k=arguments.top_k
    )
    write_pdf_report(arguments.output, report)
    print(arguments.output)


if __name__ == "__main__":
    main()
