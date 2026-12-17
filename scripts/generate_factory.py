"""Generate synthetic operational CSV tables without overwriting existing data."""

import argparse
from pathlib import Path

from deepinvestigator.datasets.factory import generate


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--readings-per-machine", type=int, default=3000)
    args = parser.parse_args()
    manifest = generate(args.output, args.seed, args.readings_per_machine)
    print(f"Validated {manifest['dataset_version']} at {args.output}")


if __name__ == "__main__":
    main()
