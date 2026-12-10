"""Run the offline M5-R1 evaluation to a new ignored directory."""

import argparse
from pathlib import Path

from deepinvestigator.evaluation.mission_workflow import run_evaluation, write_outputs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    arguments = parser.parse_args()
    write_outputs(arguments.output_dir, run_evaluation())
    print(arguments.output_dir)


if __name__ == "__main__":
    main()
