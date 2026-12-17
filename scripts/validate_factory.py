"""Validate an existing synthetic operational directory."""

import argparse
from pathlib import Path

from deepinvestigator.datasets.factory import validate


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    manifest = validate(args.input)
    print(f"Valid: {manifest['dataset_version']} at {args.input}")


if __name__ == "__main__":
    main()
