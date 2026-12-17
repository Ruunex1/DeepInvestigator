"""Conservative lexical agreement proxies, NOT natural-language correctness judgments."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from deepinvestigator.vision.detector import fingerprint

RULES: dict[str, Any] = {
    "version": "visual-label-agreement-v1",
    "objects": {
        "bottle": ["bottle", "bottles"],
        "cable": ["cable", "cables"],
        "metal_nut": ["metal nut", "metal nuts", "hex nut", "hex nuts"],
    },
    "defects": {
        "bottle": {
            "broken_large": ["large break", "large fracture", "large broken area"],
            "broken_small": ["small break", "small fracture", "small broken area"],
            "contamination": ["contamination", "contaminated"],
        },
        "cable": {
            "bent_wire": ["bent wire", "bent wires"],
            "cut_inner_insulation": ["cut inner insulation"],
            "cut_outer_insulation": ["cut outer insulation"],
            "missing_wire": ["missing wire", "missing wires"],
            "poke_insulation": ["punctured insulation", "insulation puncture"],
        },
        "metal_nut": {
            "bent": ["bent", "deformed metal nut"],
            "color": ["discoloration", "discolored", "discoloured"],
            "flip": ["flipped", "upside down"],
            "scratch": ["scratch", "scratches", "scratched"],
        },
    },
    "excluded_clause_tokens": [
        "no",
        "not",
        "without",
        "neither",
        "nor",
        "cannot",
        "may",
        "might",
        "could",
        "possibly",
        "unclear",
        "uncertain",
        "unknown",
        "whether",
        "if",
        "absence",
        "absent",
        "free",
        "possible",
        "potential",
        "likely",
        "probably",
        "appears",
        "seems",
        "suspected",
        "suggests",
    ],
    "policy": "NFKC/casefold; affirmative clauses; clear observations plus description; "
    "whole token phrases; one object then one defect within predicted object; "
    "abstentions excluded; conflicts uncovered; no stemming or broad defect inference",
}


def rules_hash() -> str:
    return fingerprint(RULES)


def match_labels(content: dict[str, Any] | None) -> dict[str, Any]:
    if not content or content["status"] == "abstained":
        return {"object": None, "defect": None, "object_candidates": [], "defect_candidates": []}
    texts = [content.get("description", "")] + [
        o["text"] for o in content["observations"] if o.get("uncertainty") == "clear"
    ]
    clauses = []
    for text in texts:
        text = (
            unicodedata.normalize("NFKC", text)
            .casefold()
            .replace("n’t", " not")
            .replace("n't", " not")
        )
        for clause in re.split(r"[.!?;\n]", text):
            words = re.findall(r"[a-z]+", clause)
            if not set(words).intersection(RULES["excluded_clause_tokens"]):
                clauses.append(" " + " ".join(words) + " ")

    def contains(phrases: list[str]) -> bool:
        return any(f" {phrase} " in clause for phrase in phrases for clause in clauses)

    objects = [name for name, phrases in RULES["objects"].items() if contains(phrases)]
    predicted = objects[0] if len(objects) == 1 else None
    defects = [
        name for name, phrases in RULES["defects"].get(predicted, {}).items() if contains(phrases)
    ]
    return {
        "object": predicted,
        "defect": defects[0] if len(defects) == 1 else None,
        "object_candidates": objects,
        "defect_candidates": defects,
    }


def label_agreement_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def rate(n: int, d: int) -> float | None:
        return n / d if d else None

    matches = [(r, match_labels(r["result"].get("content"))) for r in rows]
    objects = [(r, m) for r, m in matches if m["object"] is not None]
    eligible = [(r, m) for r, m in matches if r.get("anomalous") and r.get("defect_type")]
    defects = [(r, m) for r, m in eligible if m["defect"] is not None]
    normals = [(r, m) for r, m in matches if not r["anomalous"]]
    object_correct = sum(m["object"] == r["category"] for r, m in objects)
    defect_correct = sum(
        m["object"] == r["category"] and m["defect"] == r["defect_type"] for r, m in defects
    )
    return {
        "rules_hash": rules_hash(),
        "interpretation": "lexical agreement proxy; not semantic correctness",
        "objects_scheduled": len(rows),
        "objects_matched": len(objects),
        "object_coverage": rate(len(objects), len(rows)),
        "object_agreement_matched": rate(object_correct, len(objects)),
        "object_agreement_scheduled": rate(object_correct, len(rows)),
        "anomalous_scheduled": len(eligible),
        "defect_types_matched": len(defects),
        "defect_type_coverage": rate(len(defects), len(eligible)),
        "defect_type_agreement_matched": rate(defect_correct, len(defects)),
        "defect_type_agreement_anomalous_scheduled": rate(defect_correct, len(eligible)),
        "normal_scheduled": len(normals),
        "normal_positive_defect_assertion_rate": rate(
            sum(m["defect"] is not None for _, m in normals), len(normals)
        ),
    }
