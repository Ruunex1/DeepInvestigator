"""Opt-in real mission campaign; never imported by the historical R5a runner."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from time import perf_counter
from typing import Any

import httpx
from fastapi.testclient import TestClient

from deepinvestigator.api.app import create_app
from deepinvestigator.domain.models import MissionBudget
from deepinvestigator.evaluation.native_workflow import parse_candidates
from deepinvestigator.evaluation.ollama_runtime import available_physical_ram_bytes
from deepinvestigator.llm.models import (
    ChatMessage,
    CompletionRequest,
    CompletionResponse,
    MessageRole,
)
from deepinvestigator.llm.providers import OllamaProvider, ProviderError
from deepinvestigator.retrieval.service import RetrievalService
from deepinvestigator.semantic import SemanticVerifier, VerificationRequest, VerificationResult
from deepinvestigator.services.grounding import FindingsOutput
from deepinvestigator.services.missions import SYSTEM_POLICY, FileCheckpointStore, MissionService
from deepinvestigator.storage.local_documents import LocalDocumentStorage
from deepinvestigator.tools.documents import create_mission_tools

DATASET = Path("evals/datasets/real_llm_dev_v1.json")
REFERENCES = Path("evals/datasets/real_llm_dev_v1_references.json")
EXPECTED_MODEL_DIGEST = "845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e"
OPTIONS = dict(temperature=0, seed=42, num_ctx=8192, num_predict=768, num_gpu=0, num_thread=4)
BUDGET = MissionBudget(
    max_tokens=20000, max_elapsed_seconds=900, max_retries=0, max_tool_calls=4, max_steps=10
)


def fresh_output(path: Path) -> Path:
    path = path.resolve()
    if not path.is_relative_to(Path("data/processed").resolve()):
        raise ValueError("Output must be under ignored data/processed/")
    path.mkdir(parents=True, exist_ok=False)
    return path


def preflight(model: str) -> dict[str, Any]:
    """Metadata only: no generate/chat/pull calls."""
    with httpx.Client(base_url="http://127.0.0.1:11434", timeout=10) as client:
        version = client.get("/api/version")
        version.raise_for_status()
        tags = client.get("/api/tags")
        tags.raise_for_status()
        show = client.post("/api/show", json={"model": model})
        show.raise_for_status()
    identity = next(m for m in tags.json()["models"] if m["name"] == model)
    return {
        "version": version.json(),
        "identity": identity,
        "metadata": show.json(),
        "compatible": "tools" in show.json().get("capabilities", []),
        "available_ram_bytes": available_physical_ram_bytes(),
    }


class RecordingOllama(OllamaProvider):
    """Use production serialization/parsing, with a bounded recording transport."""

    def __init__(
        self, post: Callable[..., httpx.Response] | None = None, journal: Path | None = None
    ) -> None:
        self.wire: list[dict[str, Any]] = []
        self.journal = journal
        self.transport = post or httpx.post
        super().__init__(timeout_seconds=360, generation=OPTIONS, keep_alive="5m", post=self._send)
        self.records: list[dict[str, Any]] = []

    def _send(self, url: str, **kwargs: Any) -> httpx.Response:
        record: dict[str, Any] = {"request": kwargs["json"]}
        self.wire.append(record)
        try:
            response = self.transport(url, **kwargs)
            record["status_code"] = response.status_code
            record["raw_response"] = response.text
            return response
        except Exception as exc:
            record["error"] = repr(exc)
            raise
        finally:
            if self.journal is not None:
                self.journal.parent.mkdir(parents=True, exist_ok=True)
                with self.journal.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(record) + "\n")

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        if len(self.records) >= 2:
            raise ProviderError("Evaluation request limit exceeded")
        record: dict[str, Any] = {"request": request.model_dump(mode="json")}
        self.records.append(record)
        started = perf_counter()
        try:
            result = super().complete(request)
            record["response"] = result.model_dump(mode="json")
            return result
        except Exception as exc:
            record["error"] = repr(exc)
            raise
        finally:
            record["latency_ms"] = (perf_counter() - started) * 1000


def observe(
    case: dict[str, Any],
    root: Path,
    provider: RecordingOllama,
    retrieval: RetrievalService,
    verifier: SemanticVerifier,
    model: str,
    documents: list[Path],
) -> dict[str, Any]:
    recorder = RecordingVerifier(verifier)
    service = MissionService(
        provider=provider,
        model=model,
        default_budget=BUDGET,
        tools=create_mission_tools(retrieval),
        checkpoint_store=FileCheckpointStore(root / "checkpoints"),
        semantic_verifier=recorder,
    )
    app = create_app(
        service=service, retrieval_service=retrieval, document_storage=LocalDocumentStorage(root)
    )
    root.mkdir(parents=True, exist_ok=True)
    try:
        with TestClient(app) as client:
            for path in documents:
                response = client.post(
                    "/v1/documents",
                    files={"file": (path.name, path.read_bytes(), "application/pdf")},
                )
                response.raise_for_status()
            response = client.post("/v1/missions", json={"objective": case["objective"]})
            response.raise_for_status()
            mid = response.json()["mission_id"]
            mission = client.get(f"/v1/missions/{mid}").json()
            response = client.get(f"/v1/missions/{mid}/report")
            report = response.json() if response.status_code == 200 else None
    except Exception as exc:
        partial = {
            "error": repr(exc),
            "provider_records": provider.records,
            "wire_records": provider.wire,
            "verification": recorder.records,
            "checkpoints": [
                json.loads(p.read_text(encoding="utf-8"))
                for p in (root / "checkpoints").glob("*.json")
            ],
        }
        (root / "partial.json").write_text(json.dumps(partial, indent=2), encoding="utf-8")
        raise
    finals = [
        r["response"]["content"]
        for r in provider.records
        if "response" in r and not r["response"]["tool_calls"]
    ]
    valid, candidates = parse_candidates(finals[-1] if finals else None)
    return dict(
        mission=mission,
        report=report,
        candidates=candidates,
        candidate_envelope_valid=valid,
        provider_records=provider.records,
        wire_records=provider.wire,
        verification=recorder.records,
        checkpoint=json.loads((root / "checkpoints" / f"{mid}.json").read_text(encoding="utf-8")),
        tool_calls=[
            c for r in provider.records if "response" in r for c in r["response"]["tool_calls"]
        ],
    )


def review(
    case: dict[str, Any], reference: dict[str, Any], observed: dict[str, Any]
) -> dict[str, Any]:
    mission = observed["mission"]
    evidence = {e["id"]: e for e in mission["evidence"]}
    accepted = observed["report"]["findings"] if observed["report"] else []
    citations = {}
    for name, findings in (("candidate", observed["candidates"]), ("accepted", accepted)):
        refs = [r for f in findings for r in f["evidence_ids"]]
        citations[name] = {
            "valid": sum(r in evidence for r in refs),
            "total": len(refs),
            "covered": sum(
                bool(f["evidence_ids"]) and set(f["evidence_ids"]) <= evidence.keys()
                for f in findings
            ),
            "findings": len(findings),
        }
    complete = mission["status"] == "completed" and observed["report"] is not None
    operational = bool(
        mission["errors"]
        or mission["error"]
        or any(t["status"] != "success" for t in mission["tool_results"])
    )

    def key(f: dict[str, Any]) -> str:
        return json.dumps(f, sort_keys=True)

    consistent = (
        mission == observed["checkpoint"]
        and mission["report"] == observed["report"]
        and (
            observed["report"] is None
            or (
                accepted == mission["findings"]
                and observed["report"]["evidence"] == mission["evidence"]
            )
        )
        and not (Counter(map(key, accepted)) - Counter(map(key, observed["candidates"])))
    )
    return dict(
        observation_consistency=consistent,
        objective=case["objective"],
        reference=reference,
        observed=observed,
        citation_resolution=citations,
        proposed_review_status="human_review_required",
        technical_completion=complete,
        operational_failure=operational,
        tool_selection=[t["tool_name"] == "search_documents" for t in mission["tool_results"]],
        tool_execution=[t["status"] == "success" for t in mission["tool_results"]],
        automatic_judgment_coverage=0,
        unresolved_human_judgment=True,
        grounded_precision=None,
        unsupported_acceptance=None,
        expected_answer_coverage=None,
        evidence_recall={
            "matched": sum(
                any(
                    e.get("filename") == p["filename"] and e.get("page_number") == p["page_number"]
                    for e in evidence.values()
                )
                for p in reference.get("expected_evidence", [])
            ),
            "expected": len(reference.get("expected_evidence", [])),
        },
        functional_success=None,
        empty_report_abstention_proxy=(
            complete
            and not operational
            and consistent
            and observed["candidate_envelope_valid"]
            and not accepted
        ),
        explicit_abstention=None,
    )


def run(output: Path, model: str) -> None:
    root = fresh_output(output)

    def save(name: str, payload: Any) -> None:
        (root / name).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    try:
        results: list[dict[str, Any]] = []
        save("summary.json", summarize(results, planned=8))
        metadata = preflight(model)
        save("preflight.json", metadata)
        if not metadata["compatible"]:
            raise RuntimeError("Model does not advertise native tools")
        if metadata["available_ram_bytes"] < 8 * 1024**3:
            raise RuntimeError("At least 8 GiB available RAM required before neural loading")
        manifest = validate_inputs(metadata)
        save("configuration.json", manifest)
        from deepinvestigator.retrieval.minilm import MiniLMEmbedder
        from deepinvestigator.semantic_config import SemanticSettings, create_semantic_verifier

        retrieval = RetrievalService(mode="hybrid", embedder=MiniLMEmbedder())
        verifier = create_semantic_verifier(SemanticSettings(backend="guarded-minilm-v2"))
        if type(verifier).__name__ == "_UnavailableVerifier":
            raise RuntimeError("Pinned verifier snapshot unavailable")
        dataset = json.loads(DATASET.read_text(encoding="utf-8"))
        references = json.loads(REFERENCES.read_text(encoding="utf-8"))
        documents = [Path(p) for p in manifest["documents"]]
        for case in dataset["cases"]:
            observed = observe(
                case,
                root / case["id"],
                RecordingOllama(journal=root / case["id"] / "transport.jsonl"),
                retrieval,
                verifier,
                model,
                documents,
            )
            result = review(case, references[case["id"]], observed)
            save(case["id"] + ".json", result)
            results.append(result)
            save("summary.json", summarize(results, planned=8))
        save("status.json", {"status": "completed", "human_review": "pending"})
    except Exception as exc:
        save("status.json", {"status": "failed", "error": repr(exc)})
        raise


class RecordingVerifier:
    """Observe the actual verifier, without changing its decisions."""

    def __init__(self, verifier: SemanticVerifier) -> None:
        self.verifier = verifier
        self.records: list[dict[str, Any]] = []

    def verify(self, request: VerificationRequest) -> VerificationResult:
        record: dict[str, Any] = {"request": request.model_dump(mode="json")}
        self.records.append(record)
        try:
            result = self.verifier.verify(request)
            record["result"] = result.model_dump(mode="json")
            return result
        except Exception as exc:
            record["error"] = repr(exc)
            raise


def validate_inputs(metadata: dict[str, Any]) -> dict[str, Any]:
    """Hash and validate all local inputs before neural loading or generation."""
    from deepinvestigator.retrieval.minilm import DEFAULT_SNAPSHOT, FINGERPRINTS, verify_snapshot
    from deepinvestigator.semantic_config import SemanticSettings
    from deepinvestigator.semantic_minilm import REVISION, _fingerprint_snapshot

    digest = metadata["identity"]["digest"]
    if not re.fullmatch(r"(sha256:)?[0-9a-f]{64}", digest):
        raise ValueError("Missing or invalid model digest")
    if digest.removeprefix("sha256:") != EXPECTED_MODEL_DIGEST:
        raise ValueError("Campaign requires the unchanged real-01 Qwen model digest")
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    references = json.loads(REFERENCES.read_text(encoding="utf-8"))
    cases = dataset["cases"]
    ids = [c["id"] for c in cases]
    if len(ids) != 8 or len(set(ids)) != 8 or set(ids) != set(references):
        raise ValueError("Dataset/reference alignment requires exactly eight unique missions")
    if any(set(c) != {"id", "category", "objective"} for c in cases):
        raise ValueError("Provider-visible cases contain unexpected annotations")
    corpus = Path("evals/datasets/pdf_corpus_v1.json")
    documents = []
    for item in json.loads(corpus.read_text(encoding="utf-8"))["documents"]:
        path = Path("data/corpus") / item["filename"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != item["content_hash"]:
            raise ValueError("PDF fingerprint mismatch")
        documents.append(path)
    expected_pages = {(p.name, n) for p in documents for n in range(1, 6)}
    for reference in references.values():
        if any(
            (e["filename"], e["page_number"]) not in expected_pages
            for e in reference["expected_evidence"]
        ):
            raise ValueError("Invalid reference page")
    verify_snapshot(DEFAULT_SNAPSHOT)
    settings = SemanticSettings(backend="guarded-minilm-v2")
    if settings.snapshot.name != REVISION:
        raise ValueError("Unexpected verifier revision")
    nli = _fingerprint_snapshot(settings.snapshot)
    sources = [
        DATASET,
        REFERENCES,
        corpus,
        Path("pyproject.toml"),
        Path("uv.lock"),
        *documents,
        *Path("src").rglob("*.py"),
        *Path("scripts").rglob("*.py"),
        *Path("tests").rglob("*.py"),
        Path(".env.example"),
        Path("docs/branch-reports/m5-r5b-real-llm-evaluation.md"),
    ]
    configuration = dict(
        model=metadata["identity"],
        generation=OPTIONS,
        keep_alive="5m",
        timeout_seconds=360,
        request_limit=2,
        budget=BUDGET.model_dump(),
        retrieval="hybrid-rrf-minilm-bm25",
        reranker=None,
        verifier="guarded-minilm-v2",
        threads=4,
        registry=[t.name for t in create_mission_tools(RetrievalService()).definitions],
        documents=[str(p) for p in documents],
        embedding_snapshot=str(DEFAULT_SNAPSHOT),
        embedding_sha256=FINGERPRINTS,
        verifier_snapshot=str(settings.snapshot),
        verifier_sha256=nli,
        fingerprints={
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(sources))
        },
    )
    configuration["configuration_sha256"] = hashlib.sha256(
        json.dumps(configuration, sort_keys=True).encode()
    ).hexdigest()
    return configuration


def summarize(results: list[dict[str, Any]], *, planned: int) -> dict[str, Any]:
    def ratio(n: int, d: int) -> dict[str, Any]:
        return {
            "numerator": n,
            "denominator": d,
            "value": n / d if d else None,
            "status": "available" if d else "unavailable",
        }

    metrics = {
        name: ratio(sum(bool(r[name]) for r in results), len(results))
        for name in (
            "technical_completion",
            "operational_failure",
            "observation_consistency",
            "empty_report_abstention_proxy",
            "unresolved_human_judgment",
        )
    }
    metrics["automatic_judgment_coverage"] = ratio(0, len(results))
    metrics["campaign_observation_coverage"] = ratio(len(results), planned)
    for name in ("tool_selection", "tool_execution"):
        values = [v for r in results for v in r[name]]
        metrics[name] = ratio(sum(values), len(values))
    metrics["evidence_recall"] = ratio(
        sum(r["evidence_recall"]["matched"] for r in results),
        sum(r["evidence_recall"]["expected"] for r in results),
    )
    for stage in ("candidate", "accepted"):
        for name, n, d in (
            ("citation_validity", "valid", "total"),
            ("citation_coverage", "covered", "findings"),
        ):
            metrics[f"{stage}_{name}"] = ratio(
                sum(r["citation_resolution"][stage][n] for r in results),
                sum(r["citation_resolution"][stage][d] for r in results),
            )
    for name in (
        "functional_success",
        "grounded_precision",
        "unsupported_acceptance",
        "expected_answer_coverage",
        "explicit_abstention",
    ):
        metrics[name] = {
            "numerator": None,
            "denominator": None,
            "value": None,
            "status": "unavailable"
            if name == "explicit_abstention"
            else "pending_independent_human_review",
        }
    return metrics


def smoke(output: Path, model: str, post: Callable[..., httpx.Response] | None = None) -> None:
    """Optional inference: native echo protocol only; no evaluation data loaded."""
    root = fresh_output(output)
    provider = RecordingOllama(post=post, journal=root / "transport.jsonl")
    try:
        if post is None:
            metadata = preflight(model)
            (root / "preflight.json").write_text(json.dumps(metadata), encoding="utf-8")
            if not metadata["compatible"] or metadata["available_ram_bytes"] < 8 * 1024**3:
                raise RuntimeError("Tool capability or memory preflight failed")
        registry = create_mission_tools(RetrievalService(), policy="diagnostic")
        objective = (
            "Call echo_objective with objective='violet lantern'. After the tool result, "
            'return exactly {"findings": []}; this synthetic protocol test '
            "has no document evidence."
        )
        first = provider.complete(
            CompletionRequest(
                model=model,
                messages=[
                    ChatMessage(role=MessageRole.SYSTEM, content=SYSTEM_POLICY),
                    ChatMessage(role=MessageRole.USER, content=objective),
                ],
                tools=registry.definitions,
            )
        )
        if len(first.tool_calls) != 1 or first.tool_calls[0].name != "echo_objective":
            raise RuntimeError("Smoke requires exactly one native echo tool call")
        result = registry.execute(first.tool_calls[0])
        if result.status.value != "success":
            raise RuntimeError("Native tool execution failed")
        final = provider.complete(
            CompletionRequest(
                model=model,
                response_schema=FindingsOutput.model_json_schema(),
                messages=[
                    ChatMessage(role=MessageRole.SYSTEM, content=SYSTEM_POLICY),
                    ChatMessage(role=MessageRole.USER, content=objective),
                    ChatMessage(
                        role=MessageRole.ASSISTANT,
                        content=first.content,
                        tool_calls=first.tool_calls,
                    ),
                    ChatMessage(
                        role=MessageRole.TOOL,
                        content=result.model_dump_json(),
                        tool_call_id=first.tool_calls[0].id,
                    ),
                ],
            )
        )
        if final.tool_calls or not parse_candidates(final.content)[0]:
            raise RuntimeError("Smoke final response is not a findings envelope")
        status = {"status": "passed", "provider_records": provider.records}
    except Exception as exc:
        (root / "status.json").write_text(
            json.dumps(
                {"status": "failed", "error": repr(exc), "provider_records": provider.records}
            ),
            encoding="utf-8",
        )
        raise
    (root / "status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
