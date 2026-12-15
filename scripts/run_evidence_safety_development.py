"""One paired, offline MiniLM evidence-safety experiment on development cases."""

import argparse
import hashlib
import os
from pathlib import Path
from time import perf_counter

from deepinvestigator.evaluation.evidence_safety_runner import (
    evaluate_paired,
    load_challenge,
    write_paired,
)
from deepinvestigator.evaluation.semantic_dataset import SemanticDataset
from deepinvestigator.semantic import EvidenceExcerpt, VerificationRequest, VerificationStatus
from deepinvestigator.semantic_minilm import load_minilm

ORIGINAL = Path("evals/datasets/semantic_grounding_dev_v1.json")
CHALLENGE = Path("evals/datasets/semantic_evidence_safety_dev_v1.json")
DESIGN = Path("docs/branch-reports/m5-r3b5b-a-evidence-safety-design.md")
ORIGINAL_SHA256 = "db4e692318ff6098927630b22f76a38369a8e7010fc9cd5badcd5ad6c6cafea1"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.output_dir.exists():
        parser.error("output directory already exists")
    if not args.snapshot.is_dir():
        parser.error("pinned local MiniLM snapshot is unavailable; no download attempted")
    if _sha(ORIGINAL) != ORIGINAL_SHA256:
        parser.error("original development dataset fingerprint mismatch")
    original = SemanticDataset.model_validate_json(ORIGINAL.read_bytes())
    challenge, challenge_sha = load_challenge(CHALLENGE)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    started = perf_counter()
    verifier, model_config = load_minilm(args.snapshot, threads=4)
    cold_start_ms = (perf_counter() - started) * 1000
    warmup_request = VerificationRequest(
        claim="The pump is running.",
        evidence=(EvidenceExcerpt(evidence_id="warmup", content="The pump is running."),),
    )
    started = perf_counter()
    warmup = verifier.verify(warmup_request)
    warmup_ms = (perf_counter() - started) * 1000
    if warmup.status is not VerificationStatus.COMPLETED:
        parser.error(f"warmup failed: {warmup.status.value}")
    package_root = Path("src/deepinvestigator")
    provenance = {
        "original_dataset_sha256": ORIGINAL_SHA256,
        "challenge_dataset_sha256": challenge_sha,
        "design_sha256": _sha(DESIGN),
        "minilm_source_sha256": _sha(package_root / "semantic_minilm.py"),
        "guard_source_sha256": _sha(package_root / "evaluation/evidence_safety.py"),
        "runner_source_sha256": _sha(package_root / "evaluation/evidence_safety_runner.py"),
        "cli_source_sha256": _sha(Path(__file__)),
        "model": model_config,
        "threads": 4,
        "cold_start_ms": cold_start_ms,
        "warmup_ms": warmup_ms,
        "warmup": "one synthetic MiniLM request, excluded from scored timings",
        "paired_order": "hash-derived case order; baseline/guarded first alternates by index",
        "offline": True,
    }
    report = evaluate_paired(
        original=original,
        challenge=challenge,
        verifier=verifier,
        provenance=provenance,
    )
    write_paired(args.output_dir, report)
    print(args.output_dir / "evidence_safety.json")


if __name__ == "__main__":
    main()
