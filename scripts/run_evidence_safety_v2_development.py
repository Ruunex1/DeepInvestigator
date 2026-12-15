"""One corrective V2 paired offline MiniLM evaluation."""

import argparse
import hashlib
import os
from pathlib import Path
from time import perf_counter

from deepinvestigator.evaluation.evidence_safety_v2_runner import (
    evaluate_paired,
    load_challenge,
    write_paired,
)
from deepinvestigator.evaluation.semantic_dataset import SemanticDataset
from deepinvestigator.semantic import EvidenceExcerpt, VerificationRequest, VerificationStatus
from deepinvestigator.semantic_minilm import load_minilm

ORIGINAL = Path("evals/datasets/semantic_grounding_dev_v1.json")
CHALLENGE = Path("evals/datasets/semantic_evidence_safety_dev_v1.json")
CORRECTIVE = Path("docs/branch-reports/m5-r3b5b-c1-corrective-protocol.md")
ORIGINAL_SHA256 = "db4e692318ff6098927630b22f76a38369a8e7010fc9cd5badcd5ad6c6cafea1"
CORRECTIVE_SHA256 = "346999df263fed6a7b65f2f07b1a066a1d93a06e2a22f19feee3d7bfcd27c166"
SNAPSHOT_REVISION = "b95119ce93d3e065de6214e38cd4a97b0f2f2c6d"
V1_HASHES = {
    Path(
        "docs/branch-reports/m5-r3b5b-a-evidence-safety-design.md"
    ): "74a9a2495c329847ce815b248174d51af788604e5e7222ba0074fcacf2fd017d",
    CHALLENGE: "024d15d35e66d1b287b98447c5f6b2d335f8bbfbfe0f1e2843b75287e6b7b010",
    Path(
        "data/processed/m5-r3b5b-evidence-safety-dev-01/evidence_safety.json"
    ): "17af778915feeb10fe4a62a4026bf6c9952c533b88f29424ab6268577459a59b",
    Path(
        "src/deepinvestigator/evaluation/evidence_safety.py"
    ): "4e07815a4b0fa22a57a56f6c7b75280cc570b8b177a1655a593f71b4de7b08c4",
    Path(
        "src/deepinvestigator/evaluation/evidence_safety_runner.py"
    ): "0ceea891197bc05bfea254d1c5dd555d31bba8c9e3e3811e4989b9af63a211df",
    Path(
        "scripts/run_evidence_safety_development.py"
    ): "2e97b809ecda6cebf6c8203d66e5004e0312afe7911e7038ebe4f215ef82fbdc",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.output_dir.exists():
        parser.error("output directory already exists")
    if not args.snapshot.is_dir() or args.snapshot.name != SNAPSHOT_REVISION:
        parser.error("pinned local MiniLM snapshot is unavailable; no download attempted")
    if _sha(CORRECTIVE) != CORRECTIVE_SHA256:
        parser.error("frozen corrective protocol fingerprint mismatch")
    for path, digest in V1_HASHES.items():
        if not path.is_file() or _sha(path) != digest:
            parser.error(f"V1 provenance mismatch: {path}")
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
        "corrective_protocol_sha256": _sha(CORRECTIVE),
        "v1_report_sha256": V1_HASHES[
            Path("data/processed/m5-r3b5b-evidence-safety-dev-01/evidence_safety.json")
        ],
        "minilm_source_sha256": _sha(package_root / "semantic_minilm.py"),
        "guard_source_sha256": _sha(package_root / "evaluation/evidence_safety_v2.py"),
        "runner_source_sha256": _sha(package_root / "evaluation/evidence_safety_v2_runner.py"),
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
