"""Run the separately versioned offline native workflow evaluation."""

import argparse
from pathlib import Path

from deepinvestigator.evaluation.native_workflow import run, write


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    write(args.output_dir, run())
    print(args.output_dir)


if __name__ == "__main__":
    main()
