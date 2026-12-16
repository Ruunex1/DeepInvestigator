"""Run the deterministic development system evaluation (no model inference)."""

import argparse
from pathlib import Path

from deepinvestigator.evaluation.system import run, write

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.output_dir.exists():
        raise FileExistsError(args.output_dir)
    write(args.output_dir, run())
