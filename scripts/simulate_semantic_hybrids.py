"""Replay saved development semantic reports without loading any model."""

import argparse
from pathlib import Path

from deepinvestigator.evaluation.semantic_hybrid import load_inputs, simulate, write_simulation


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset", type=Path, default=Path("evals/datasets/semantic_grounding_dev_v1.json")
    )
    for backend in ("rules", "minilm", "deberta", "ollama"):
        parser.add_argument(f"--{backend}-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    reports = {
        name: getattr(args, f"{name}_report") for name in ("rules", "minilm", "deberta", "ollama")
    }
    dataset, loaded = load_inputs(args.dataset, reports)
    write_simulation(args.output_dir, simulate(dataset, loaded))
    print(args.output_dir / "semantic_hybrid.json")


if __name__ == "__main__":
    main()
