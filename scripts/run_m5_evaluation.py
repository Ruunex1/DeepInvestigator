"""Run M5's deterministic local baseline comparison."""

from __future__ import annotations

import argparse
from pathlib import Path

from deepinvestigator.evaluation.runner import load_cases, run_baselines, write_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("evals/datasets/missions_v1.jsonl"))
    parser.add_argument("--split", choices=("development", "heldout"), default="heldout")
    parser.add_argument(
        "--output", type=Path, default=Path("evals/reports/m5_baseline_report.json")
    )
    arguments = parser.parse_args()
    runs = run_baselines(load_cases(arguments.dataset), split=arguments.split)
    write_report(arguments.output, runs, split=arguments.split)
    print(arguments.output)


if __name__ == "__main__":
    main()
