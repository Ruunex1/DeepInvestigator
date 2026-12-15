"""Run a semantic verifier on the development dataset only."""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from time import perf_counter

from deepinvestigator.evaluation.semantic_runner import run_development, write_report
from deepinvestigator.semantic import EvidenceExcerpt, VerificationRequest, VerificationStatus
from deepinvestigator.semantic_rules import ConservativeRuleVerifier


def run_ollama(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Opt-in, gated local run; never entered by the default rules path."""
    from deepinvestigator.evaluation.ollama_runtime import (
        OllamaMemoryMonitor,
        available_physical_ram_bytes,
    )
    from deepinvestigator.llm.providers import (
        OllamaProvider,
        OllamaStructuredOptions,
        ProviderError,
    )
    from deepinvestigator.semantic_ollama import (
        FIXED_GENERATION,
        KEEP_ALIVE,
        OLLAMA_VERSION,
        PROMPT_SHA256,
        PROMPT_VERSION,
        RAM_GATE_BYTES,
        RESPONSE_SCHEMA,
        TIMEOUT_SECONDS,
        OllamaSemanticVerifier,
        inspect_local_model,
    )

    if args.snapshot is not None or args.threads != 4:
        parser.error("Ollama uses its installed model and exactly four CPU threads")
    if args.output_dir.exists():
        parser.error("Output directory already exists")
    started = perf_counter()
    available = available_physical_ram_bytes()
    if available < RAM_GATE_BYTES:
        parser.exit(1, f"Ollama requires 8 GiB available RAM; found {available} bytes.\n")
    try:
        model_info = inspect_local_model()
    except ProviderError as exc:
        parser.exit(1, f"Ollama preflight failed: {exc}\n")
    settings = dict(FIXED_GENERATION)
    provider = OllamaProvider(
        timeout_seconds=TIMEOUT_SECONDS,
        structured=OllamaStructuredOptions(
            schema=RESPONSE_SCHEMA,
            generation=settings,
            keep_alive=KEEP_ALIVE,
            truncate=False,
            shift=False,
        ),
    )
    verifier = OllamaSemanticVerifier(provider)
    monitor = OllamaMemoryMonitor()
    monitor.start()
    try:
        cold_started = perf_counter()
        warmup = verifier.verify(
            VerificationRequest(
                claim="The pump is running.",
                evidence=(EvidenceExcerpt(evidence_id="warmup", content="The pump is running."),),
            )
        )
        if warmup.status is not VerificationStatus.COMPLETED:
            parser.exit(1, f"Ollama warmup {warmup.status.value}: {warmup.diagnostic}\n")
        cold_warmup_ms = (perf_counter() - cold_started) * 1_000
        server_load_ns = verifier.last_load_duration_ns
        configuration = {
            **model_info,
            "ollama_version": OLLAMA_VERSION,
            "generation": settings,
            "truncate": False,
            "shift": False,
            "keep_alive": KEEP_ALIVE,
            "timeout_seconds": TIMEOUT_SECONDS,
            "sequential_requests": True,
            "prompt_version": PROMPT_VERSION,
            "prompt_sha256": PROMPT_SHA256,
            "provider_source_sha256": hashlib.sha256(
                Path(sys.modules[OllamaProvider.__module__].__file__).read_bytes()
            ).hexdigest(),
            "cli_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "memory_sampler_source_sha256": hashlib.sha256(
                Path(sys.modules[OllamaMemoryMonitor.__module__].__file__).read_bytes()
            ).hexdigest(),
            "cold_warmup_ms": cold_warmup_ms,
            "server_load_duration_ns": server_load_ns,
            "available_ram_before_run_bytes": available,
            "context_budget_method": (
                "conservative UTF-8 bytes plus template reserve; not exact tokens"
            ),
        }
        report = run_development(
            Path("evals/datasets/semantic_grounding_dev_v1.json"),
            verifier,
            backend_id=verifier.verifier_id,
            configuration=configuration,
        )
    finally:
        memory = monitor.stop()
    report["configuration"]["process_memory"] = memory
    write_report(args.output_dir, report)
    total_ms = (perf_counter() - started) * 1_000
    (args.output_dir / "ollama_runtime.json").write_text(
        json.dumps({"total_benchmark_ms": total_ms}, indent=2) + "\n", encoding="utf-8"
    )
    print(args.output_dir)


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
    parser.add_argument(
        "--backend", choices=("rules", "minilm", "deberta", "ollama"), default="rules"
    )
    parser.add_argument("--snapshot", type=Path, help="Local pinned neural snapshot directory.")
    parser.add_argument("--threads", type=int, default=4, help="Neural CPU intra-op threads.")
    args = parser.parse_args()
    if args.backend == "ollama":
        run_ollama(args, parser)
        return
    if args.backend == "rules":
        if args.snapshot is not None:
            parser.error("--snapshot requires a neural backend")
        verifier = ConservativeRuleVerifier()
        configuration = {}
    else:
        backend_name = "MiniLM" if args.backend == "minilm" else "DeBERTa"
        if args.snapshot is None or args.threads < 1:
            parser.error(f"{backend_name} requires --snapshot and a positive --threads value")
        if args.output_dir.exists():
            parser.error("Output directory already exists")
        if args.backend == "minilm":
            from deepinvestigator.semantic_minilm import MiniLMLoadError as NeuralLoadError
            from deepinvestigator.semantic_minilm import load_minilm as load_neural
        else:
            from deepinvestigator.semantic_deberta import DeBERTaLoadError as NeuralLoadError
            from deepinvestigator.semantic_deberta import load_deberta as load_neural

        start = perf_counter()
        try:
            verifier, configuration = load_neural(args.snapshot, threads=args.threads)
        except NeuralLoadError as exc:
            parser.exit(1, f"{backend_name} startup {exc.status.value}: {exc}\n")
        configuration["cold_start_ms"] = (perf_counter() - start) * 1000
        start = perf_counter()
        warmup = verifier.verify(
            VerificationRequest(
                claim="The pump is running.",
                evidence=(EvidenceExcerpt(evidence_id="warmup", content="The pump is running."),),
            )
        )
        if warmup.status is not VerificationStatus.COMPLETED:
            parser.exit(1, f"{backend_name} warmup {warmup.status.value}: {warmup.diagnostic}\n")
        configuration["warmup_ms"] = (perf_counter() - start) * 1000
    report = run_development(
        Path("evals/datasets/semantic_grounding_dev_v1.json"),
        verifier,
        backend_id=verifier.verifier_id,
        configuration=configuration,
    )
    if args.backend != "rules":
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
