"""One frozen, offline three-arm semantic held-out evaluation."""

import hashlib
import json
import os
from pathlib import Path
from time import perf_counter
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from deepinvestigator.evaluation.evidence_safety_v2 import GuardedMiniLMV2Verifier
from deepinvestigator.evaluation.evidence_safety_v2_runner import write_paired
from deepinvestigator.evaluation.semantic_metrics import SemanticObservation, semantic_metrics
from deepinvestigator.semantic import (
    EvidenceExcerpt,
    SemanticVerdict,
    VerificationRequest,
    VerificationResult,
    VerificationStatus,
    validate_verification,
)
from deepinvestigator.semantic_minilm import load_minilm
from deepinvestigator.semantic_rules import ConservativeRuleVerifier

DATASET = Path("evals/datasets/semantic_grounding_heldout_reviewed_provisional_v1.json")
EXPECTED = "25840e2479ad825553e97e9211752a81e31affb2448424aa37a34a6adf54b2fc"
REVISION = "b95119ce93d3e065de6214e38cd4a97b0f2f2c6d"
SNAPSHOT = Path("data/processed/model-cache/minilm-nli") / REVISION
OUTPUT = Path("data/processed/m5-r3b6-semantic-heldout-01")


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    verdict: SemanticVerdict
    rationale: str = Field(min_length=1)


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(pattern=r"^h_[0-9a-f]{12}$")
    split: Literal["candidate_heldout"]
    category: str = Field(min_length=1)
    request: VerificationRequest
    reference: Reference

    @model_validator(mode="after")
    def evidence_for_label(self) -> Self:
        if self.reference.verdict is not SemanticVerdict.INSUFFICIENT and not self.request.evidence:
            raise ValueError("Definitive label requires evidence")
        return self


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal["semantic-grounding-heldout-reviewed-provisional-v1"]
    status: Literal["provisional_not_evaluated"]
    cases: tuple[Case, ...] = Field(min_length=30, max_length=30)

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        if len({case.id for case in self.cases}) != len(self.cases):
            raise ValueError("Duplicate case IDs")
        return self


def load_frozen() -> tuple[Dataset, str]:
    raw = DATASET.read_bytes()
    canonical = raw.replace(b"\r\n", b"\n")
    if b"\r" in canonical or hashlib.sha256(canonical).hexdigest() != EXPECTED:
        raise ValueError("Frozen dataset fingerprint mismatch")
    return Dataset.model_validate_json(canonical), hashlib.sha256(raw).hexdigest()


def main() -> None:
    dataset, raw_sha = load_frozen()
    if OUTPUT.exists() or not SNAPSHOT.is_dir():
        raise ValueError("Output exists or pinned local snapshot unavailable")
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    started = perf_counter()
    minilm, model = load_minilm(SNAPSHOT, threads=4)
    cold_ms = (perf_counter() - started) * 1000
    warmup = minilm.verify(
        VerificationRequest(
            claim="The pump is running.",
            evidence=(EvidenceExcerpt(evidence_id="warmup", content="The pump is running."),),
        )
    )
    if warmup.status is not VerificationStatus.COMPLETED:
        raise RuntimeError("MiniLM warmup failed")
    rules = ConservativeRuleVerifier()
    guarded = GuardedMiniLMV2Verifier(minilm)
    observations: dict[str, list[SemanticObservation]] = {
        name: [] for name in ("rules", "minilm", "guarded")
    }
    calls = {"rules": 0, "minilm": 0, "guarded": 0}
    interventions = 0
    rows = []
    ordered = sorted(
        dataset.cases,
        key=lambda case: hashlib.sha256(("semantic-heldout-v1:" + case.id).encode()).hexdigest(),
    )
    for index, case in enumerate(ordered):
        request = case.request.model_copy(deep=True)
        outputs = {}
        order = ("rules", "minilm", "guarded") if index % 2 == 0 else ("guarded", "minilm", "rules")
        for arm in order:
            started = perf_counter()
            try:
                if arm == "guarded":
                    trace = guarded.verify_with_trace(request)
                    result = trace.result
                    calls[arm] += int(trace.backend_called)
                    interventions += int(trace.decision.blocked)
                else:
                    result = (rules if arm == "rules" else minilm).verify(request)
                    calls[arm] += 1
                result = VerificationResult.model_validate(result)
                validate_verification(request, result)
            except TimeoutError:
                result = VerificationResult(status=VerificationStatus.UNAVAILABLE, verifier_id=arm)
            except Exception:
                result = VerificationResult(status=VerificationStatus.ERROR, verifier_id=arm)
            elapsed = (perf_counter() - started) * 1000
            observations[arm].append(SemanticObservation(case.reference.verdict, result, elapsed))
            outputs[arm] = {
                "status": result.status.value,
                "verdict": result.verdict.value if result.verdict else None,
                "latency_ms": elapsed,
            }
        rows.append(
            {
                "id": case.id,
                "category": case.category,
                "reference": case.reference.verdict.value,
                "order": order,
                "predictions": outputs,
            }
        )
    metrics = {arm: semantic_metrics(items) for arm, items in observations.items()}
    baseline, candidate = metrics["minilm"], metrics["guarded"]

    def supported(arm: str) -> int:
        return int(metrics[arm]["supported_claim_acceptance_recall"]["numerator"])

    selected = (
        candidate["operational_failure_rate"]["numerator"] == 0
        and candidate["end_to_end_unsafe_acceptance"]["numerator"]
        <= baseline["end_to_end_unsafe_acceptance"]["numerator"]
        and candidate["macro_f1"]["value"] is not None
        and baseline["macro_f1"]["value"] is not None
        and candidate["macro_f1"]["value"] >= baseline["macro_f1"]["value"] - 0.05
        and supported("guarded") >= supported("minilm") - 1
    )

    def sha(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    report = {
        "protocol": "semantic-heldout-v1",
        "dataset_sha256_raw": raw_sha,
        "dataset_sha256_canonical": EXPECTED,
        "normalization": "CRLF to LF in memory only",
        "model": model,
        "cold_load_ms": cold_ms,
        "threads": 4,
        "offline": True,
        "implementation_sha256": {
            str(path): sha(path)
            for path in (
                Path(__file__),
                Path("src/deepinvestigator/semantic_minilm.py"),
                Path("src/deepinvestigator/semantic_rules.py"),
                Path("src/deepinvestigator/evaluation/evidence_safety_v2.py"),
                Path("src/deepinvestigator/evaluation/semantic_metrics.py"),
            )
        },
        "backend_calls": calls,
        "guard_interventions": interventions,
        "metrics": metrics,
        "cases": rows,
        "candidate_decision": "guarded_minilm_v2" if selected else "unchanged_minilm",
        "default": "rules",
    }
    write_paired(OUTPUT, report)
    print(
        json.dumps(
            {"output": str(OUTPUT), "candidate": report["candidate_decision"], "metrics": metrics},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
