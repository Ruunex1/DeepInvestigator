"""Explicit real-LLM evaluation entry point; preflight never runs inference."""

import argparse
import json
from pathlib import Path

from deepinvestigator.evaluation.real_llm import preflight, run, smoke

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen2.5:7b")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--smoke", action="store_true")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    if args.preflight:
        print(json.dumps(preflight(args.model), indent=2))
    elif args.output_dir is None:
        parser.error("--output-dir is required for inference")
    elif args.smoke:
        smoke(args.output_dir, args.model)
    else:
        run(args.output_dir, args.model)
