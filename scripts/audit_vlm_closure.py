"""Read-only aggregate audit: no model loading and no production metric implementations.

Only sanitized aggregates/hashes are exported. Model contracts are imported solely to
revalidate outputs and identify required fields; arithmetic/matching are independent.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from deepinvestigator.vision.language import VisualDescription


def identity(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def divide(n: int | float, d: int) -> float | None:
    return n / d if d else None


def norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def quantile(values: list[float], q: float) -> float | None:
    ordered = sorted(values)
    if not ordered:
        return None
    at = (len(ordered) - 1) * q
    lower, upper = math.floor(at), math.ceil(at)
    return (
        ordered[lower] * (upper - at) + ordered[upper] * (at - lower)
        if lower != upper
        else ordered[lower]
    )


def lexical(content: dict[str, Any], rules: dict[str, Any]) -> tuple[str | None, str | None]:
    if content["status"] == "abstained":
        return None, None
    pieces = [content["description"]] + [
        o["text"] for o in content["observations"] if o["uncertainty"] == "clear"
    ]
    clauses = []
    for text in pieces:
        text = (
            unicodedata.normalize("NFKC", text)
            .casefold()
            .replace("n’t", " not")
            .replace("n't", " not")
        )
        for clause in re.split(r"[.!?;\n]", text):
            words = re.findall("[a-z]+", clause)
            if not any(w in rules["excluded_clause_tokens"] for w in words):
                clauses.append(words)

    def hit(phrases: list[str]) -> bool:
        for phrase in phrases:
            target = phrase.split()
            if any(
                words[i : i + len(target)] == target
                for words in clauses
                for i in range(len(words) - len(target) + 1)
            ):
                return True
        return False

    objects = [name for name, phrases in rules["objects"].items() if hit(phrases)]
    if len(objects) != 1:
        return None, None
    types = [name for name, phrases in rules["defects"][objects[0]].items() if hit(phrases)]
    return objects[0], types[0] if len(types) == 1 else None


def recompute(rows: list[dict[str, Any]], rules: dict[str, Any]) -> dict[str, Any]:
    valid = [r for r in rows if "content" in r["result"]]
    decided = [r for r in valid if r["result"]["content"]["appearance"] != "indeterminate"]
    tp = sum(
        r["anomalous"] and r["result"]["content"]["appearance"] == "visible_irregularity"
        for r in decided
    )
    fp = sum(
        not r["anomalous"] and r["result"]["content"]["appearance"] == "visible_irregularity"
        for r in decided
    )
    fn = sum(r["anomalous"] for r in decided) - tp
    tn = sum(not r["anomalous"] for r in decided) - fp
    recall, specificity = divide(tp, tp + fn), divide(tn, tn + fp)
    observations = [
        [norm(o["text"]) for o in r["result"]["content"]["observations"]] for r in valid
    ]
    count = sum(map(len, observations))
    duplicates = sum(sum(c - 1 for c in Counter(texts).values()) for texts in observations)
    pairs = [(r, lexical(r["result"]["content"], rules)) for r in valid]
    object_matches = [(r, pred) for r, pred in pairs if pred[0] is not None]
    types = [(r, pred) for r, pred in pairs if r["anomalous"] and pred[1] is not None]
    anomalies = sum(r["anomalous"] for r in rows)
    normals = len(rows) - anomalies
    object_correct = sum(pred[0] == r["category"] for r, pred in object_matches)
    type_correct = sum(pred == (r["category"], r["defect_type"]) for r, pred in types)
    abstentions = sum(r["result"]["content"]["status"] == "abstained" for r in valid)
    attempted = sum(r["attempted"] for r in rows)
    latencies = [r["elapsed_seconds"] for r in rows if r["attempted"]]
    return {
        "scheduled": len(rows),
        "attempted": attempted,
        "valid": len(valid),
        "schema_validity_scheduled": divide(len(valid), len(rows)),
        "schema_validity_attempted": divide(len(valid), attempted),
        "operational_coverage": divide(len(valid), len(rows)),
        "appearance_confusion_decided_only": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "balanced_accuracy_decided_only": (recall + specificity) / 2
        if recall is not None and specificity is not None
        else None,
        "decision_coverage": divide(len(decided), len(rows)),
        "indeterminate_count": len(valid) - len(decided),
        "indeterminate_rate_valid": divide(len(valid) - len(decided), len(valid)),
        "abstained_count": abstentions,
        "abstention_rate_valid": divide(abstentions, len(valid)),
        "observations": count,
        "duplicate_excess_observations": duplicates,
        "exact_normalized_duplicate_rate": divide(duplicates, count),
        "warm_attempt_p50_seconds": quantile(latencies, 0.5),
        "warm_attempt_p95_seconds": quantile(latencies, 0.95),
        "tokens": {
            name: sum(r["tokens"].get(name, 0) for r in rows)
            for name in ("input_tokens", "output_tokens", "visual_tokens")
        },
        "categories": dict(Counter(r["category"] for r in rows)),
        "lexical_label_agreement": {
            "rules_hash": identity(rules),
            "interpretation": "lexical agreement proxy; not semantic correctness",
            "objects_scheduled": len(rows),
            "objects_matched": len(object_matches),
            "object_coverage": divide(len(object_matches), len(rows)),
            "object_agreement_matched": divide(object_correct, len(object_matches)),
            "object_agreement_scheduled": divide(object_correct, len(rows)),
            "anomalous_scheduled": anomalies,
            "defect_types_matched": len(types),
            "defect_type_coverage": divide(len(types), anomalies),
            "defect_type_agreement_matched": divide(type_correct, len(types)),
            "defect_type_agreement_anomalous_scheduled": divide(type_correct, anomalies),
            "normal_scheduled": normals,
            "normal_positive_defect_assertion_rate": divide(
                sum(not r["anomalous"] and pred[1] is not None for r, pred in pairs), normals
            ),
        },
    }


def compare(actual: Any, expected: Any) -> None:
    if isinstance(actual, dict):
        assert actual.keys() == expected.keys(), "aggregate keys differ"
        for key in actual:
            compare(actual[key], expected[key])
    elif isinstance(actual, float):
        assert isinstance(expected, (int, float)) and math.isclose(
            actual, expected, abs_tol=1e-9
        ), "metric mismatch"
    else:
        assert actual == expected, "metric mismatch"


def audit(root: Path, package_name: str, run_id: str) -> dict[str, Any]:
    package = root / "data/processed" / package_name
    run = package / "runs" / run_id
    frozen = json.loads((run / "freeze.private.json").read_text())
    assert frozen == json.loads((package / "sample.private.json").read_text()), "freeze changed"
    identities = json.loads((package / "identity.json").read_text())
    assert identity(frozen) == identities["freeze_id"], "freeze identity mismatch"
    assert identity(frozen["configuration"]) == identities["configuration_id"], (
        "model identity mismatch"
    )
    assert identity(VisualDescription.model_json_schema()) == frozen["schema_hash"], "schema drift"
    rules = json.loads((package / "matching-rules.json").read_text())
    assert identity(rules) == identities["matching_rules_hash"], "matching rules drift"
    summary = json.loads((run / "summary.json").read_text())
    assert summary["freeze_id"] == identities["freeze_id"], "summary freeze mismatch"
    rows = [json.loads(line) for line in (run / "records.private.jsonl").read_text().splitlines()]
    assert len(rows) == len(frozen["assets"]) == 30
    assert (
        identity([{k: a[k] for k in ("asset_id", "sha256")} for a in frozen["assets"]])
        == identities["sample_id"]
    )
    required = {
        name for name, field in VisualDescription.model_fields.items() if field.is_required()
    }
    source_root = (root / "data/raw/mvtec_ad").resolve()
    failures: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    failed_positions = []
    for i, (row, asset) in enumerate(zip(rows, frozen["assets"], strict=True)):
        source = (source_root / asset["relative_path"]).resolve()
        assert source.is_relative_to(source_root) and file_hash(source) == asset["sha256"]
        assert row["asset_id"] == asset["asset_id"] and row["asset_hash"] == asset["sha256"]
        assert (row["category"], row["anomalous"], row["defect_type"]) == (
            asset["category"],
            asset["anomalous"],
            asset["defect_type"],
        )
        content = row["result"].get("content")
        if content is not None:
            VisualDescription.model_validate_json(json.dumps(content))
            assert (
                VisualDescription.model_validate_json(row["raw_generated_text"]).model_dump(
                    mode="json"
                )
                == content
            ), "raw/accepted output mismatch"
            provenance = row["result"]["provenance"]
            assert (
                provenance["asset_id"] == asset["asset_id"]
                and provenance["asset_hash"] == asset["sha256"]
            )
            assert provenance["configuration"] == frozen["configuration"]
            assert provenance["configuration_hash"] == frozen["service_configuration_hash"]
            assert provenance["schema_hash"] == frozen["schema_hash"]
        elif row["attempted"]:
            assert row["result"]["code"] == "invalid_output"
            assert row["tokens"]["eos_present"] is True
            assert row["tokens"]["output_tokens"] < frozen["settings"]["max_new_tokens"]
            parsed = json.loads(row["raw_generated_text"])
            absent = required - set(parsed)
            missing.update(absent)
            try:
                VisualDescription.model_validate_json(json.dumps(parsed))
            except ValidationError as error:
                assert all(e["type"] == "missing" for e in error.errors()), "unexpected rejection"
                failures["schema_incomplete_json_with_eos"] += 1
            else:
                raise AssertionError("rejected JSON passes schema")
            assert row["tokens"]["diagnostic_reasons"] == ["schema_validation_failed"]
            failed_positions.append(i)
    metrics = recompute(rows, rules)
    compare(metrics, summary["metrics"])
    row_peak = max(r["memory"]["peak_bytes"] for r in rows if r.get("memory"))
    assert row_peak == summary["worker_memory"]["peak_bytes"], "recorded peak mismatch"
    # Read the exact frozen prompt from its source literal without importing its adapter.
    import ast

    tree = ast.parse((root / "src/deepinvestigator/vision/local_vlm.py").read_text())
    prompt = next(
        ast.literal_eval(n.value)
        for n in tree.body
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "PROMPT" for t in n.targets)
    )
    assert hashlib.sha256(prompt.encode()).hexdigest() == frozen["configuration"]["prompt_hash"]
    example, _ = json.JSONDecoder().raw_decode(prompt[prompt.index("{") :])
    contents = [r["result"]["content"] for r in rows if "content" in r["result"]]
    observations = [o for c in contents for o in c["observations"]]
    descendants = sum(i + 1 < len(rows) and rows[i + 1]["attempted"] for i in failed_positions)
    return {
        "run_id": run_id,
        "identities": identities,
        "metrics_independently_recomputed": metrics,
        "anomaly_recall_decided_only": divide(
            metrics["appearance_confusion_decided_only"]["tp"],
            metrics["appearance_confusion_decided_only"]["tp"]
            + metrics["appearance_confusion_decided_only"]["fn"],
        ),
        "failure_classification": dict(failures),
        "verified_source_images": len(rows),
        "peak_working_set_from_rows": row_peak,
        "missing_required_field_counts": dict(missing),
        "failures_followed_by_another_attempt": descendants,
        "reproduction": {
            "valid_outputs": len(contents),
            "exact_descriptions": sum(c["description"] == example["description"] for c in contents),
            "exact_observation_occurrences": sum(
                o["text"] == example["observations"][0]["text"] for o in observations
            ),
            "observation_occurrences": len(observations),
            "whole_parsed_example_matches": sum(c == example for c in contents),
            "near_example_only_extra_duplicate": sum(
                c != example and {**c, "observations": [c["observations"][0]]} == example
                for c in contents
            ),
        },
        "recorded_not_independently_retimed": {
            k: summary[k]
            for k in (
                "cold_load_seconds",
                "cold_start_end_to_end_seconds",
                "worker_memory",
                "cleanup_complete",
            )
        },
        "human_semantic_metrics": summary["human_semantic_metrics"],
        "artifact_hashes": {
            name: file_hash(run / filename)
            for name, filename in (
                ("records", "records.private.jsonl"),
                ("summary", "summary.json"),
                ("freeze", "freeze.private.json"),
            )
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    original = audit(root, "vlm-benchmark-v2-auto", "e14ce9e605dd459f91d5c65ca15376c0")
    final = audit(root, "vlm-benchmark-v2-auto-exec2", "3c44496dda474d94b067561aa9159830")
    for key in ("sample_id", "configuration_id", "matching_rules_hash"):
        assert original["identities"][key] == final["identities"][key], "experiment changed"
    # Latest sources are verifiable; the earlier worker is deliberately superseded.
    frozen = json.loads(
        (root / "data/processed/vlm-benchmark-v2-auto-exec2/sample.private.json").read_text()
    )
    assert all(file_hash(root / name) == digest for name, digest in frozen["source_hashes"].items())
    assert final["failures_followed_by_another_attempt"] == 7
    result = {
        "audit_version": "vlm-closure-audit-v1",
        "audit_source_sha256": file_hash(Path(__file__)),
        "original": original,
        "final": final,
        "decision": "PatchCore selected experimental detector; SmolVLM2 opt-in observations only; "
        "no trusted visual evidence or production-readiness claim",
        "semantic_correctness": "not independently evaluated",
    }
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print("Independent aggregate audit passed; sanitized report written. No inference.")


if __name__ == "__main__":
    main()
