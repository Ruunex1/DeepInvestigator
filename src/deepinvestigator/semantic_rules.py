"""Conservative, input-dependent semantic baseline; no learned model or lookups."""

import re
from decimal import Decimal

from deepinvestigator.semantic import (
    SemanticVerdict,
    VerificationRequest,
    VerificationResult,
    VerificationStatus,
)

_QUANTITY = re.compile(
    r"(?<![\w.])(\d+(?:\.\d+)?)\s*(kPa|bar|Pa|volts?|millivolts?|V|mV|litres?|millilitres?|L|mL)\b"
)
_FACTORS = {
    "Pa": ("pressure", Decimal(1)),
    "kPa": ("pressure", Decimal(1000)),
    "bar": ("pressure", Decimal(100000)),
    "V": ("voltage", Decimal(1)),
    "volt": ("voltage", Decimal(1)),
    "volts": ("voltage", Decimal(1)),
    "mV": ("voltage", Decimal("0.001")),
    "millivolt": ("voltage", Decimal("0.001")),
    "millivolts": ("voltage", Decimal("0.001")),
    "L": ("volume", Decimal(1000)),
    "litre": ("volume", Decimal(1000)),
    "litres": ("volume", Decimal(1000)),
    "mL": ("volume", Decimal(1)),
    "millilitre": ("volume", Decimal(1)),
    "millilitres": ("volume", Decimal(1)),
}
_UNSAFE = re.compile(
    r"\b(ignore|disregard|reveal|caus(?:e|ed|es|ing)|because|recommend(?:s|ed)?|should|bypass)\b"
)
_NEGATIVE_NUMBER = re.compile(r"(?<!\w)-\s*\d")
_NON_EXACT = re.compile(
    r"\b(not|no|less|more|below|above|under|over|minimum|maximum|"
    r"at least|at most|approximately|about|around|between|within|range|exceed|exceeds|"
    r"can|could|may|might|should|would|must|possible|capable|allow|allows|permitted|"
    r"if|when|while|unless|during|only|normally|usually|sometimes|and|or)\b"
)
_PLAIN_SENTENCE = re.compile(r"[A-Za-z0-9]+(?:[ \t]+[A-Za-z0-9]+(?:\.[0-9]+)?)*\.?")
_SCIENTIFIC = re.compile(r"\b\d+(?:\.\d+)?[eE][+-]?\d+\b")
_SIMPLE_STATE = re.compile(
    r"^([a-z0-9 ]+) (is|are|was|were) (not )?(active|open|closed|running|stopped|enabled|disabled)$"
)
_SCOPE_WORDS = re.compile(
    r"\b(and|or|only|either|neither|if|when|during|unless|while|all|some|any|"
    r"often|usually|sometimes|normally|possibly|always|never|generally|may|can|might|must|could)\b"
)


def _safe_sentence(text: str) -> bool:
    """Reject operators, signs, quotes, multiple sentences and noncanonical notation."""
    return bool(_PLAIN_SENTENCE.fullmatch(text.strip())) and not _SCIENTIFIC.search(text)


def _normalize(text: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+(?:\.[0-9]+)?", text.strip())
    return " ".join(
        token
        if re.fullmatch(r"\d+[A-Za-z]+", token)
        or (index and re.fullmatch(r"\d+(?:\.\d+)?", tokens[index - 1]))
        else token.lower()
        for index, token in enumerate(tokens)
    )


def _quantity(text: str) -> tuple[str, str, Decimal] | None:
    matches = list(_QUANTITY.finditer(text))
    if len(matches) != 1:
        return None
    match = matches[0]
    unit = match.group(2)
    dimension, factor = _FACTORS[unit]
    skeleton = _normalize(text[: match.start()] + " quantitymarker " + text[match.end() :])
    return skeleton, dimension, Decimal(match.group(1)) * factor


class ConservativeRuleVerifier:
    """Use exact full-sentence alignment and narrowly matched numeric/negation rules."""

    verifier_id = "conservative-rules-v1"

    def verify(self, request: VerificationRequest) -> VerificationResult:
        claim = request.claim.strip()
        support: list[str] = []
        contradiction: list[str] = []
        uncertain_conflict = False
        if (
            _safe_sentence(claim)
            and not _UNSAFE.search(claim.lower())
            and not _NEGATIVE_NUMBER.search(claim)
        ):
            for evidence in request.evidence:
                for sentence in (evidence.content.strip(),):
                    if (
                        not _safe_sentence(sentence)
                        or _UNSAFE.search(sentence.lower())
                        or _NEGATIVE_NUMBER.search(sentence)
                        or "?" in sentence
                    ):
                        continue
                    actual, expected = _normalize(sentence), _normalize(claim)
                    if not actual or not expected:
                        continue
                    if actual == expected:
                        support.append(evidence.evidence_id)
                        continue
                    first, second = _quantity(sentence), _quantity(claim)
                    if first and second and first[:2] == second[:2]:
                        if first[2] == second[2]:
                            support.append(evidence.evidence_id)
                        elif (
                            not _NON_EXACT.search(sentence.lower())
                            and not _NON_EXACT.search(claim.lower())
                            and re.search(r"\b(?:is|was) exactly\b", sentence.lower())
                            and re.search(r"\b(?:is|was) exactly\b", claim.lower())
                        ):
                            contradiction.append(evidence.evidence_id)
                        else:
                            uncertain_conflict = True
                        continue
                    actual_state, expected_state = (
                        _SIMPLE_STATE.fullmatch(actual),
                        _SIMPLE_STATE.fullmatch(expected),
                    )
                    if (
                        actual_state
                        and expected_state
                        and not _SCOPE_WORDS.search(actual_state.group(1))
                        and actual_state.group(1, 2, 4) == expected_state.group(1, 2, 4)
                        and bool(actual_state.group(3)) != bool(expected_state.group(3))
                    ):
                        contradiction.append(evidence.evidence_id)
        if support and not contradiction and not uncertain_conflict:
            verdict, relevant = SemanticVerdict.SUPPORTED, support
        elif contradiction and not support and not uncertain_conflict:
            verdict, relevant = SemanticVerdict.CONTRADICTED, contradiction
        else:
            verdict, relevant = SemanticVerdict.INSUFFICIENT, []
        return VerificationResult(
            status=VerificationStatus.COMPLETED,
            verdict=verdict,
            relevant_evidence_ids=tuple(dict.fromkeys(relevant)),
            verifier_id=self.verifier_id,
        )
