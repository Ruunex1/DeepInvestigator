"""Run the deterministic semantic baseline on the development dataset only."""

import argparse
from pathlib import Path

from deepinvestigator.evaluation.semantic_runner import run_development, write_report
from deepinvestigator.semantic_rules import ConservativeRuleVerifier


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    verifier = ConservativeRuleVerifier()
    report = run_development(
        Path("evals/datasets/semantic_grounding_dev_v1.json"),
        verifier,
        backend_id=verifier.verifier_id,
    )
    write_report(args.output_dir, report)
    print(args.output_dir)


if __name__ == "__main__":
    main()
