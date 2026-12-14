"""Pinned, optional DeBERTa NLI comparison using the shared MiniLM policy."""

from pathlib import Path
from typing import Any, cast

from deepinvestigator.semantic import VerificationStatus
from deepinvestigator.semantic_minilm import (
    MiniLMLoadError,
    MiniLMVerifier,
    _fingerprint_pinned_snapshot,
    _load_nli,
)

MODEL_ID = "cross-encoder/nli-deberta-v3-base"
REVISION = "6c749ce3425cd33b46d187e45b92bbf96ee12ec7"
LICENSE = "apache-2.0"
WEIGHT_SHA256 = "d8148c6d49e0a7925134294c56326c71fe0ab1dc390e37355e00c7efbb488afa"
METADATA_BLOBS = {
    "config.json": "f421929530a688a116ac1f95911e6aa06bd4820d",
    "tokenizer.json": "12cc2e86bad0e731393847b017b32a7405ebd4f8",
    "tokenizer_config.json": "734481711f0d172bd376a6d06c545286d58d8159",
    "special_tokens_map.json": "21ee423233314af53c84b2a229398f8b425672f5",
}
LABELS = {0: "contradiction", 1: "entailment", 2: "neutral"}
ARCHITECTURE = "DebertaV2ForSequenceClassification"
# Hugging Face lists 184,424,963 safetensors elements, including 512 I64 buffers.
# Transformers model.num_parameters() counts the 184,424,451 model parameters.
PARAMETERS = 184_424_451
SAFETENSORS_ELEMENTS = 184_424_963


class DeBERTaVerifier(MiniLMVerifier):
    """The identical pairwise decision policy with a distinct backend identity."""

    verifier_id = "deberta-nli-fp32-v1"


DeBERTaLoadError = MiniLMLoadError


def _fingerprint_snapshot(snapshot: Path) -> dict[str, str]:
    return _fingerprint_pinned_snapshot(snapshot, METADATA_BLOBS, WEIGHT_SHA256, "DeBERTa")


def load_deberta(snapshot: Path, *, threads: int) -> tuple[DeBERTaVerifier, dict[str, Any]]:
    """Load only the verified local safetensors snapshot, without fallback."""
    if threads != 4:
        raise DeBERTaLoadError(
            VerificationStatus.ERROR, "DeBERTa comparison requires four threads."
        )
    verifier, metadata = _load_nli(
        snapshot,
        threads=threads,
        verifier_type=DeBERTaVerifier,
        fingerprint=_fingerprint_snapshot,
        model_id=MODEL_ID,
        revision=REVISION,
        labels=LABELS,
        model_name="DeBERTa",
        architecture=ARCHITECTURE,
        parameters=PARAMETERS,
    )
    metadata["license"] = LICENSE
    metadata["safetensors_elements"] = SAFETENSORS_ELEMENTS
    return cast(DeBERTaVerifier, verifier), metadata
