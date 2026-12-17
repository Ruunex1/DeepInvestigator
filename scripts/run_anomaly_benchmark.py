"""Explicit full benchmark entrypoint; no downloads or dependency synchronization."""

import argparse
from pathlib import Path

from run_vision_cpu_pilot import memory, runtime

from deepinvestigator.evaluation.anomaly_benchmark import run_campaign


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, default=Path("data/raw/mvtec_ad"))
    parser.add_argument(
        "--weights",
        type=Path,
        default=Path("data/processed/vision/model-cache/resnet18-f37072fd.pth"),
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if Path("data/processed/vision").resolve() not in args.output.resolve().parents:
        parser.error("--output must be a fresh directory beneath ignored data/processed/vision")
    run_campaign(
        args.dataset_root,
        args.weights,
        args.output,
        memory=memory,
        runtime=lambda: runtime(Path("uv.lock")),
    )


if __name__ == "__main__":
    main()
