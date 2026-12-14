"""Run a semantic verifier on the development dataset only."""

import argparse
import sys
from pathlib import Path
from time import perf_counter

from deepinvestigator.evaluation.semantic_runner import run_development, write_report
from deepinvestigator.semantic import EvidenceExcerpt, VerificationRequest, VerificationStatus
from deepinvestigator.semantic_rules import ConservativeRuleVerifier


def peak_working_set_bytes() -> int:
    if sys.platform == "win32":
        from ctypes import Structure, WinDLL, byref, c_size_t, sizeof
        from ctypes.wintypes import DWORD, HANDLE

        class MemoryCounters(Structure):
            _fields_ = [
                ("cb", DWORD),
                ("page_fault_count", DWORD),
                ("peak_working_set", c_size_t),
                ("other_counters", c_size_t * 7),
            ]

        current_process = WinDLL("kernel32").GetCurrentProcess
        current_process.restype = HANDLE
        counters = MemoryCounters()
        counters.cb = sizeof(counters)
        if not WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo(
            HANDLE(current_process()), byref(counters), DWORD(counters.cb)
        ):
            raise OSError("Could not read Windows process memory counters.")
        return int(counters.peak_working_set)

    import resource

    maximum = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(maximum if sys.platform == "darwin" else maximum * 1024)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--backend", choices=("rules", "minilm"), default="rules")
    parser.add_argument("--snapshot", type=Path, help="Local pinned MiniLM snapshot directory.")
    parser.add_argument("--threads", type=int, default=4, help="MiniLM CPU intra-op threads.")
    args = parser.parse_args()
    if args.backend == "rules":
        if args.snapshot is not None:
            parser.error("--snapshot requires --backend minilm")
        verifier = ConservativeRuleVerifier()
        configuration = {}
    else:
        from deepinvestigator.semantic_minilm import MiniLMLoadError, load_minilm

        if args.snapshot is None or args.threads < 1:
            parser.error("MiniLM requires --snapshot and a positive --threads value")
        if args.output_dir.exists():
            parser.error("Output directory already exists")
        start = perf_counter()
        try:
            verifier, configuration = load_minilm(args.snapshot, threads=args.threads)
        except MiniLMLoadError as exc:
            parser.exit(1, f"MiniLM startup {exc.status.value}: {exc}\n")
        configuration["cold_start_ms"] = (perf_counter() - start) * 1000
        start = perf_counter()
        warmup = verifier.verify(
            VerificationRequest(
                claim="The pump is running.",
                evidence=(EvidenceExcerpt(evidence_id="warmup", content="The pump is running."),),
            )
        )
        if warmup.status is not VerificationStatus.COMPLETED:
            parser.exit(1, f"MiniLM warmup {warmup.status.value}: {warmup.diagnostic}\n")
        configuration["warmup_ms"] = (perf_counter() - start) * 1000
    report = run_development(
        Path("evals/datasets/semantic_grounding_dev_v1.json"),
        verifier,
        backend_id=verifier.verifier_id,
        configuration=configuration,
    )
    if args.backend == "minilm":
        configuration = report["configuration"]
        configuration["peak_process_ram_bytes"] = peak_working_set_bytes()
        configuration["peak_process_ram_method"] = (
            "Windows GetProcessMemoryInfo PeakWorkingSetSize"
            if sys.platform == "win32"
            else "getrusage(RUSAGE_SELF).ru_maxrss"
        )
    write_report(args.output_dir, report)
    print(args.output_dir)


if __name__ == "__main__":
    main()
