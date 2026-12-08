"""Environment-selected LLM providers with a safe local default."""

from __future__ import annotations

import os
from dataclasses import dataclass

from deepinvestigator.llm.providers import (
    BedrockProvider,
    LLMProvider,
    MockLLMProvider,
    OllamaProvider,
)


@dataclass(frozen=True)
class LLMSettings:
    """Validated non-secret LLM settings read from the environment."""

    provider: str = "mock"
    model_id: str = "mock-model"
    aws_region: str = "eu-north-1"
    timeout_seconds: float = 30.0
    max_tokens: int = 512
    temperature: float | None = None
    top_p: float | None = None

    @classmethod
    def from_environment(cls) -> LLMSettings:
        return cls(
            provider=os.environ.get("DEEPINVESTIGATOR_LLM_PROVIDER", "mock").lower(),
            model_id=os.environ.get("DEEPINVESTIGATOR_LLM_MODEL_ID", "mock-model"),
            aws_region=os.environ.get("DEEPINVESTIGATOR_AWS_REGION", "eu-north-1"),
            timeout_seconds=float(os.environ.get("DEEPINVESTIGATOR_LLM_TIMEOUT_SECONDS", "30")),
            max_tokens=int(os.environ.get("DEEPINVESTIGATOR_LLM_MAX_TOKENS", "512")),
            temperature=_optional_float("DEEPINVESTIGATOR_LLM_TEMPERATURE"),
            top_p=_optional_float("DEEPINVESTIGATOR_LLM_TOP_P"),
        )


def create_llm_provider(settings: LLMSettings | None = None) -> LLMProvider:
    """Build the configured provider without performing a runtime inference request."""
    resolved = settings or LLMSettings.from_environment()
    if resolved.provider == "mock":
        return MockLLMProvider()
    if resolved.provider == "ollama":
        return OllamaProvider(timeout_seconds=resolved.timeout_seconds)
    if resolved.provider == "bedrock":
        return BedrockProvider(
            region_name=resolved.aws_region,
            max_tokens=resolved.max_tokens,
            temperature=resolved.temperature,
            top_p=resolved.top_p,
            timeout_seconds=resolved.timeout_seconds,
        )
    raise ValueError("DEEPINVESTIGATOR_LLM_PROVIDER must be mock, ollama, or bedrock")


def _optional_float(name: str) -> float | None:
    value = os.environ.get(name)
    return float(value) if value else None
