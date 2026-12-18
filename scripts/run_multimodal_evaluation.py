"""Run the scripted development suite to a new explicit output; never overwrite reports."""

import argparse
import json
from pathlib import Path

from deepinvestigator.evaluation.multimodal import DATASET, run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists; choose a fresh path")
    report = run(args.dataset.resolve())
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps({"metrics": report["metrics"], "strata": report["strata"]}))


if __name__ == "__main__":
    main()
